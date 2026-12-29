"""The calendar of a business: what it has to do again and again, and by which day.

The deadlines are those of ``regelverk/frister.md``, read from the rule package. A fact that
is missing is an error, never a guessed date.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.periods import AccountingPeriods, FinancialYear, Period, YearDeviation
from my_accountant.rules.holidays import next_weekday
from my_accountant.rules.package import Rule, RulePackage

_DAY = timedelta(days=1)

# How the parameters of the rules spell the months.
_MONTHS = (
    "januari",
    "februari",
    "mars",
    "april",
    "maj",
    "juni",
    "juli",
    "augusti",
    "september",
    "oktober",
    "november",
    "december",
)
# The days a tax year ends on, as month and day. Any other year counts as one that ends on
# the next of them (SFL 3 kap. 5 §).
_TAX_YEAR_ENDS = ((4, 30), (6, 30), (8, 31), (12, 31))


class VatPeriod(StrEnum):
    """How often VAT is reported. ``NONE`` is a business not registered for it."""

    MONTH = "MONTH"
    QUARTER = "QUARTER"
    YEAR = "YEAR"
    NONE = "NONE"


class Interval(StrEnum):
    MONTH = "MONTH"
    QUARTER = "QUARTER"
    YEAR = "YEAR"

    @property
    def months(self) -> int:
        return {"MONTH": 1, "QUARTER": 3, "YEAR": 12}[self]


class ActivityKind(StrEnum):
    VAT = "VAT"
    EMPLOYER_RETURN = "EMPLOYER_RETURN"
    EMPLOYER_PAYMENT = "EMPLOYER_PAYMENT"
    """Only when it is due before the return, as for a large taxpayer."""
    PRELIMINARY_TAX = "PRELIMINARY_TAX"
    INCOME_TAX_RETURN = "INCOME_TAX_RETURN"
    ANNUAL_MEETING = "ANNUAL_MEETING"
    ANNUAL_REPORT = "ANNUAL_REPORT"
    YEAR_END_CLOSING = "YEAR_END_CLOSING"
    RECONCILIATION = "RECONCILIATION"
    """Of the accounts that the business has chosen. No law gives it a day."""

    @property
    def label(self) -> str:
        """The activity in Swedish."""
        return {
            "VAT": "moms",
            "EMPLOYER_RETURN": "arbetsgivardeklaration",
            "EMPLOYER_PAYMENT": "betalning av skatteavdrag och arbetsgivaravgifter",
            "PRELIMINARY_TAX": "preliminärskatt",
            "INCOME_TAX_RETURN": "inkomstdeklaration",
            "ANNUAL_MEETING": "årsstämma",
            "ANNUAL_REPORT": "årsredovisning",
            "YEAR_END_CLOSING": "årsbokslut",
            "RECONCILIATION": "avstämning",
        }[self]


class CalendarErrorCode(StrEnum):
    INCOMPLETE_PROFILE = "INCOMPLETE_PROFILE"


class CalendarError(ValueError):
    """The deadlines cannot be known. ``field`` is what is missing in the profile."""

    def __init__(self, field: str, problem: str) -> None:
        super().__init__(f"{field}: {problem}")
        self.code = CalendarErrorCode.INCOMPLETE_PROFILE
        self.field = field


@dataclass(frozen=True, slots=True)
class Dated[T]:
    """A fact that applies from a day until the next one does."""

    valid_from: date
    value: T


@dataclass(frozen=True, slots=True)
class ObligationProfile:
    """What decides the obligations of a business. Dated facts are oldest first."""

    company_form: CompanyForm
    financial_years: tuple[FinancialYear, ...]
    vat_periods: tuple[Dated[VatPeriod], ...]
    is_employer: tuple[Dated[bool], ...]
    has_preliminary_tax: tuple[Dated[bool], ...]
    eu_trade: tuple[Dated[bool], ...]
    large_taxpayer: tuple[Dated[bool], ...]
    """Whether the VAT base is expected to be above 40 mnkr for the tax year."""


@dataclass(frozen=True, slots=True)
class CustomActivity:
    """Something the business wants to be reminded of. No law moves its day."""

    id: str
    name: str
    first_due: date
    interval: Interval
    last_due: date | None = None


@dataclass(frozen=True, slots=True)
class CalendarActivity:
    kind: str
    """An ``ActivityKind``, or the id of a custom activity. Unique together with ``period``."""
    period: str
    due_date: date
    rule_id: str | None
    """None for a custom activity and for a reconciliation."""


def activities(
    profile: ObligationProfile,
    custom: Sequence[CustomActivity],
    rules: RulePackage,
    start: date,
    end: date,
    reconciled: Sequence[Period] = (),
) -> list[CalendarActivity]:
    """Everything that is due from ``start`` to ``end``, in the order of the days.

    ``reconciled`` is the months that the business has something to reconcile for.
    """
    if end < start:
        raise ValueError(f"intervallet slutar {end}, före det börjar {start}")
    found = [*_Statutory(profile, rules, start, end).all()]
    for activity in custom:
        if activity.id in set(ActivityKind):
            raise ValueError(f"en egen aktivitet kan inte ha id {activity.id}")
        found += _occurrences(activity, start, end)
    for month in reconciled:
        due = _month_start(month.year * 12 + month.month + 1) - _DAY  # The end of the next month.
        if start <= due <= end:
            found.append(CalendarActivity(ActivityKind.RECONCILIATION, str(month), due, None))
    return sorted(found, key=lambda a: (a.due_date, a.kind, a.period))


def _occurrences(activity: CustomActivity, start: date, end: date) -> Iterator[CalendarActivity]:
    last = min(end, activity.last_due or end)
    count = 0
    while (due := _add_months(activity.first_due, count * activity.interval.months)) <= last:
        if due >= start:
            yield CalendarActivity(activity.id, _month_name(_month_index(due)), due, None)
        count += 1


class _Statutory:
    """The obligations of a business that are due in an interval.

    A fact is only asked for when it decides something in the interval. Hence each
    obligation first looks at the days that are possible, whatever the facts are.
    """

    def __init__(
        self, profile: ObligationProfile, rules: RulePackage, start: date, end: date
    ) -> None:
        years = profile.financial_years
        AccountingPeriods(years)  # raises ValueError unless they follow on each other
        if not years:
            raise CalendarError("financial_years", "räkenskapsåren saknas")
        if years[-1].deviation != YearDeviation.CEASED and years[-1].end < end:
            raise CalendarError(
                "financial_years", f"räkenskapsåret efter {years[-1].end} saknas, till {end}"
            )
        if years[0].deviation != YearDeviation.STARTED:
            before = years[0].start - _DAY
            if _last_deadline(profile.company_form, rules, before) >= start:
                raise CalendarError(
                    "financial_years",
                    f"räkenskapsåret som slutar {before} saknas, och har frister från {start}",
                )
        self._profile = profile
        self._rules = rules
        self._start, self._end = start, end
        self._months = range(_month_index(years[0].start), _month_index(years[-1].end) + 1)

    def all(self) -> Iterator[CalendarActivity]:
        for month in self._months:
            yield from self._monthly_vat(month)
            yield from self._employer(month)
        for quarter in sorted({month // 3 for month in self._months}):
            yield from self._quarterly_vat(quarter)
        rule = self._rules.rule("R-FRIST-09")
        for month in _tax_months(rule, self._profile.financial_years):
            yield from self._preliminary_tax(rule, month)
        for year in self._profile.financial_years:
            yield from self._yearly_vat(year)
            yield from self._closing(year)

    # --- The obligations ---

    def _monthly_vat(self, month: int) -> Iterator[CalendarActivity]:
        small, large = self._rules.rule("R-FRIST-01"), self._rules.rule("R-FRIST-02")
        if not self._concerns(_after_month(small, month), _after_month(large, month)):
            return
        first, last = self._days(month, month)
        if VatPeriod.MONTH in self._vat_periods(first, last):
            rule = large if self._is_large(last) else small
            due = _after_month(rule, month)
            yield from self._due(ActivityKind.VAT, _month_name(month), due, rule)

    def _quarterly_vat(self, quarter: int) -> Iterator[CalendarActivity]:
        rule = self._rules.rule("R-FRIST-03")
        due = _after_month(rule, quarter * 3 + 2)
        if not self._concerns(due):
            return
        first, last = self._days(quarter * 3, quarter * 3 + 2)
        if VatPeriod.QUARTER in self._vat_periods(first, last):
            self._require_small(VatPeriod.QUARTER, first, last)
            name = f"{quarter // 4}-Q{quarter % 4 + 1}"
            yield from self._due(ActivityKind.VAT, name, due, rule)

    def _yearly_vat(self, year: FinancialYear) -> Iterator[CalendarActivity]:
        abroad = self._rules.rule("R-FRIST-06")
        due_abroad = _after_month(abroad, _month_index(year.end))
        if self._profile.company_form == CompanyForm.EF:
            domestic = self._rules.rule("R-FRIST-04")
            due_domestic = _next_year(domestic, year.end)
        else:
            domestic = self._rules.rule("R-FRIST-05")
            due_domestic = _by_year_end(domestic, year.end)
        if not self._concerns(due_abroad, due_domestic):
            return
        if VatPeriod.YEAR in self._vat_periods(year.start, year.end):
            self._require_small(VatPeriod.YEAR, year.start, year.end)
            if self._trades_abroad(year):
                yield from self._due(ActivityKind.VAT, _year_name(year), due_abroad, abroad)
            else:
                yield from self._due(ActivityKind.VAT, _year_name(year), due_domestic, domestic)

    def _trades_abroad(self, year: FinancialYear) -> bool:
        """Whether there is EU trade on any of the days that VAT is reported for the year."""
        facts = self._profile.eu_trade
        return any(
            True in _during(facts, "eu_trade", first, last)
            for value, first, last in _spans(self._profile.vat_periods, year.start, year.end)
            if value == VatPeriod.YEAR
        )

    def _employer(self, month: int) -> Iterator[CalendarActivity]:
        small, large = self._rules.rule("R-FRIST-07"), self._rules.rule("R-FRIST-08")
        due_small, due_large = _after_month(small, month), _after_month(large, month)
        payment = _after_month(large, month, "betalning_")
        if not self._concerns(due_small, due_large, payment):
            return
        first, last = self._days(month, month)
        if True not in _during(self._profile.is_employer, "is_employer", first, last):
            return
        name = _month_name(month)
        if self._is_large(last):
            yield from self._due(ActivityKind.EMPLOYER_RETURN, name, due_large, large)
            yield from self._due(ActivityKind.EMPLOYER_PAYMENT, name, payment, large)
        else:
            yield from self._due(ActivityKind.EMPLOYER_RETURN, name, due_small, small)

    def _preliminary_tax(self, rule: Rule, month: int) -> Iterator[CalendarActivity]:
        day = _day_in_month(rule, month)
        large_name = f"dag_{_MONTHS[month % 12]}_större"
        differs = large_name in rule.parameters
        day_large = _month_start(month).replace(day=rule.integer(large_name)) if differs else day
        if not self._concerns(day, day_large):
            return
        facts = self._profile.has_preliminary_tax
        if True in _during(facts, "has_preliminary_tax", day_large, day_large):
            due = day_large if differs and self._is_large(day_large) else day
            yield from self._due(ActivityKind.PRELIMINARY_TAX, _month_name(month), due, rule)

    def _closing(self, year: FinancialYear) -> Iterator[CalendarActivity]:
        for kind, rule, day in _closing_days(self._profile.company_form, self._rules, year.end):
            yield from self._due(kind, _year_name(year), day, rule)

    # --- The interval and the facts ---

    def _concerns(self, *days: date) -> bool:
        return any(self._start <= next_weekday(day) <= self._end for day in days)

    def _due(
        self, kind: ActivityKind, period: str, day: date, rule: Rule
    ) -> Iterator[CalendarActivity]:
        if self._concerns(day):
            yield CalendarActivity(kind, period, next_weekday(day), rule.id)

    def _days(self, first_month: int, last_month: int) -> tuple[date, date]:
        """The first and last day of the months that lie in a financial year."""
        years = self._profile.financial_years
        return (
            max(_month_start(first_month), years[0].start),
            min(_month_start(last_month + 1) - _DAY, years[-1].end),
        )

    def _vat_periods(self, first: date, last: date) -> set[VatPeriod]:
        return _during(self._profile.vat_periods, "vat_periods", first, last)

    def _is_large(self, day: date) -> bool:
        return True in _during(self._profile.large_taxpayer, "large_taxpayer", day, day)

    def _require_small(self, period: VatPeriod, first: date, last: date) -> None:
        """There is no deadline for a large taxpayer that does not report VAT every month."""
        for value, _, day in _spans(self._profile.vat_periods, first, last):
            if value == period and self._is_large(day):
                raise CalendarError(
                    "vat_periods",
                    f"ett bolag över 40 mnkr redovisar moms varje månad, men har {period} {day}",
                )


def _during[T](facts: Sequence[Dated[T]], name: str, first: date, last: date) -> set[T]:
    """Every value that applies on some day from ``first`` to ``last``."""
    if not facts or facts[0].valid_from > first:
        raise CalendarError(name, f"uppgiften saknas för {first}")
    return {value for value, _, _ in _spans(facts, first, last)}


def _spans[T](facts: Sequence[Dated[T]], first: date, last: date) -> Iterator[tuple[T, date, date]]:
    """Each value with the days from ``first`` to ``last`` when it applies."""
    ends = [following.valid_from - _DAY for following in facts[1:]] + [last]
    for fact, end in zip(facts, ends, strict=True):
        begins, stops = max(fact.valid_from, first), min(end, last)
        if begins <= stops:
            yield fact.value, begins, stops


def _closing_days(
    form: CompanyForm, rules: RulePackage, year_end: date
) -> Iterator[tuple[ActivityKind, Rule, date]]:
    """What follows from the end of a financial year, whatever the other facts are."""
    if form == CompanyForm.EF:
        tax = rules.rule("R-FRIST-11")
        yield ActivityKind.INCOME_TAX_RETURN, tax, _next_year(tax, year_end)
        by_months = {ActivityKind.YEAR_END_CLOSING: "R-FRIST-14"}
    else:
        tax = rules.rule("R-FRIST-10")
        yield ActivityKind.INCOME_TAX_RETURN, tax, _by_year_end(tax, year_end)
        by_months = {
            ActivityKind.ANNUAL_MEETING: "R-FRIST-12",
            ActivityKind.ANNUAL_REPORT: "R-FRIST-13",
        }
    for kind, rule_id in by_months.items():
        rule = rules.rule(rule_id)
        yield kind, rule, _add_months(year_end, rule.integer("månader_efter"))


def _last_deadline(form: CompanyForm, rules: RulePackage, year_end: date) -> date:
    """The last day that anything can be due for a financial year. VAT for a year with EU
    trade and everything monthly come earlier than these."""
    days = [day for _, _, day in _closing_days(form, rules, year_end)]
    if form == CompanyForm.EF:
        days.append(_next_year(rules.rule("R-FRIST-04"), year_end))
    else:
        days.append(_by_year_end(rules.rule("R-FRIST-05"), year_end))
    return next_weekday(max(days))


# --- Days from the parameters of a rule, before they are moved from holidays ---


def _after_month(rule: Rule, month: int, prefix: str = "") -> date:
    """The day in a later month, counted from the last month of a period."""
    return _day_in_month(rule, month + rule.integer("månader_efter"), prefix)


def _day_in_month(rule: Rule, month: int, prefix: str = "") -> date:
    special = f"{prefix}dag_{_MONTHS[month % 12]}"
    name = special if special in rule.parameters else f"{prefix}dag"
    return _month_start(month).replace(day=rule.integer(name))


def _next_year(rule: Rule, year_end: date) -> date:
    last = rule.month_day("senast")
    return date(year_end.year + 1, last.month, last.day)


def _by_year_end(rule: Rule, year_end: date) -> date:
    end = _tax_year_end(year_end)
    due = rule.month_day(f"slut_{end.day}_{_MONTHS[end.month - 1]}")
    same_year = date(end.year, due.month, due.day)
    return same_year if same_year > end else same_year.replace(year=end.year + 1)


def _tax_year_end(end: date) -> date:
    return min(day for m, d in _TAX_YEAR_ENDS if (day := date(end.year, m, d)) >= end)


def _tax_months(rule: Rule, years: Sequence[FinancialYear]) -> range:
    """When the preliminary tax is paid (SFL 62 kap. 4 §).

    That is every month from the second one of the first tax year to the one after the last.
    A year that does not end on one of the four dates counts as one that ends on the next. A
    short one then counts as twelve months, but the business pays nothing before it exists.
    """
    first, last = years[0], years[-1]
    start, end = _month_index(first.start), _month_index(first.end)
    counted_end = _month_index(_tax_year_end(first.end))
    counted_start = min(start + counted_end - end, counted_end - 11)
    return range(
        max(start, counted_start) + rule.integer("första_månad") - 1,
        _month_index(_tax_year_end(last.end)) + rule.integer("månader_efter_årets_slut") + 1,
    )


# --- Months, counted from year 0 ---


def _month_index(day: date) -> int:
    return day.year * 12 + day.month - 1


def _month_start(month: int) -> date:
    return date(month // 12, month % 12 + 1, 1)


def _month_name(month: int) -> str:
    return f"{month // 12}-{month % 12 + 1:02}"


def _year_name(year: FinancialYear) -> str:
    first, last = _month_index(year.start), _month_index(year.end)
    if first % 12 == 0 and last == first + 11:
        return str(year.end.year)
    return f"{_month_name(first)}/{_month_name(last)}"


def _add_months(day: date, months: int) -> date:
    """The day with the same number, or the last one of the month (lagen 1930:173, 1 §)."""
    month = _month_index(day) + months
    last = _month_start(month + 1) - _DAY
    return last.replace(day=min(day.day, last.day))
