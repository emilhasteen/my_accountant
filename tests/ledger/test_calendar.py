"""Acceptance and property tests for the calendar, bound to specs/karna/kalender.feature.

Interface under test, in ``ledger.calendar``:

* ``ObligationProfile``: ``financial_years`` in order, and every other fact but
  ``company_form`` as ``Dated(valid_from, value)``, oldest first, since it can change.
* ``ActivityKind`` has a Swedish ``label``. A custom activity has its own ``id`` as ``kind``.
* ``period`` is ``2027-02``, ``2027-Q1`` or a financial year: ``2026`` for a calendar year
  and ``2026-07/2027-06`` for any other. Preliminary tax and custom activities are named by
  the month when they are due, before any holiday.
* ``activities(profile, custom, rules, start, end)`` has the activities whose ``due_date``
  is from ``start`` to ``end``, both included.
* ``CalendarError`` (a ``ValueError``) has ``code`` and ``field``. A fact is needed for every
  day of the periods in question that lies in a financial year. The years must
  reach ``end`` unless the business ceased, and go back to every year with a deadline from
  ``start`` unless the first one is ``STARTED``.
* ``activities(..., reconciled)`` takes the months that there is something to reconcile for.
  Each is due on the last day of the next month, which no holiday moves.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from itertools import pairwise

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.calendar import (
    ActivityKind,
    CalendarActivity,
    CalendarError,
    CalendarErrorCode,
    CustomActivity,
    Dated,
    Interval,
    ObligationProfile,
    VatPeriod,
    activities,
)
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.periods import FinancialYear, Period, YearDeviation
from my_accountant.rules.holidays import next_weekday
from my_accountant.rules.package import package_for

scenarios("karna/kalender.feature")

AB, EF = CompanyForm.AB, CompanyForm.EF
DAY = timedelta(days=1)
RULES = package_for(FinancialYear(date(2026, 1, 1), date(2026, 12, 31), AB))
YEAR_2027 = (date(2027, 1, 1), date(2027, 12, 31))


def month_start(index: int) -> date:
    return date(index // 12, index % 12 + 1, 1)


def years_ending(month: int, form: CompanyForm = AB, first: int = 2025) -> list[FinancialYear]:
    """Five financial years. The first one ends in the given month of ``first``."""
    ends = [(first + n) * 12 + month for n in range(5)]
    return [FinancialYear(month_start(e - 12), month_start(e) - DAY, form) for e in ends]


def always[T](value: T) -> tuple[Dated[T], ...]:
    return (Dated(date(2020, 1, 1), value),)


def company(
    form: CompanyForm = AB,
    *,
    years: Sequence[FinancialYear] | None = None,
    vat: VatPeriod = VatPeriod.NONE,
    employer: bool = False,
    preliminary_tax: bool = False,
    eu_trade: bool = False,
    large: bool = False,
) -> ObligationProfile:
    return ObligationProfile(
        company_form=form,
        financial_years=tuple(years or years_ending(12, form)),
        vat_periods=always(vat),
        is_employer=always(employer),
        has_preliminary_tax=always(preliminary_tax),
        eu_trade=always(eu_trade),
        large_taxpayer=always(large),
    )


def calendar(
    profile: ObligationProfile, start: date = date(2026, 1, 1), end: date = date(2028, 12, 31)
) -> list[CalendarActivity]:
    return activities(profile, [], RULES, start, end)


def days(found: Sequence[CalendarActivity], kind: str) -> dict[str, str]:
    """The due date of each period, for one kind."""
    return {a.period: a.due_date.isoformat() for a in found if a.kind == kind}


# --- Scenarios ---


@dataclass
class Ctx:
    profile: ObligationProfile = field(default_factory=company)
    several: list[ObligationProfile] = field(default_factory=lambda: [])
    custom: list[CustomActivity] = field(default_factory=lambda: [])
    found: list[CalendarActivity] = field(default_factory=lambda: [])
    vat: list[list[CalendarActivity]] = field(default_factory=lambda: [])
    error: CalendarError | None = None

    def only(self, label: str, period: str) -> CalendarActivity:
        [kind] = [kind for kind in ActivityKind if kind.label == label]
        [found] = [a for a in calendar(self.profile) if (a.kind, a.period) == (kind, period)]
        return found


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given("ett aktiebolag med kvartalsmoms")
def _(ctx: Ctx) -> None:
    ctx.profile = company(vat=VatPeriod.QUARTER)


@given(parsers.parse("ett aktiebolag som är arbetsgivare med {size} 40 mnkr i omsättning"))
def _(ctx: Ctx, size: str) -> None:
    ctx.profile = company(employer=True, large={"högst": False, "över": True}[size])


@given('ett aktiebolag med räkenskapsår som slutar "2026-12-31"')
def _(ctx: Ctx) -> None:
    ctx.profile = company(AB)


@given('en enskild firma med räkenskapsår som slutar "2026-12-31"')
@given("en enskild firma som inte är arbetsgivare")
def _(ctx: Ctx) -> None:
    ctx.profile = company(EF)


@given("ett aktiebolag med månadsmoms, ett med kvartalsmoms och ett med årsmoms")
def _(ctx: Ctx) -> None:
    kinds = (VatPeriod.MONTH, VatPeriod.QUARTER, VatPeriod.YEAR)
    ctx.several = [company(vat=kind) for kind in kinds]


@given(parsers.parse('ett aktiebolag med kvartalsmoms som byter till månadsmoms "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.several = [switching(VatPeriod.QUARTER, VatPeriod.MONTH, date.fromisoformat(day))]


@given(parsers.parse('den egna aktiviteten "{name}" varje månad från "{day}"'))
def _(ctx: Ctx, name: str, day: str) -> None:
    ctx.custom = [CustomActivity("egen-1", name, date.fromisoformat(day), Interval.MONTH)]


@given("ett momsregistrerat aktiebolag utan angiven momsperiod")
def _(ctx: Ctx) -> None:
    ctx.profile = replace(company(), vat_periods=())


@when(parsers.parse('aktiviteten "{label}" för "{period}" beräknas'))
def _(ctx: Ctx, label: str, period: str) -> None:
    ctx.found = [ctx.only(label, period)]


@when(parsers.re(r'aktiviteten "(?P<label>\w+)" beräknas'))
def _(ctx: Ctx, label: str) -> None:
    ctx.found = [ctx.only(label, "2026")]


@when("kalendern för 2027 beräknas")
def _(ctx: Ctx) -> None:
    try:
        ctx.found = calendar(ctx.profile, *YEAR_2027)
    except CalendarError as error:
        ctx.error = error


@when("momsaktiviteterna för perioder som slutar under 2027 beräknas för vart och ett")
@when("momsaktiviteterna för perioder som slutar under 2027 beräknas")
def _(ctx: Ctx) -> None:
    ctx.vat = [
        [a for a in calendar(p) if a.kind == ActivityKind.VAT and a.period.startswith("2027")]
        for p in ctx.several
    ]


@when(parsers.parse('kalendern för "{start}" till "{end}" beräknas'))
def _(ctx: Ctx, start: str, end: str) -> None:
    interval = date.fromisoformat(start), date.fromisoformat(end)
    ctx.found = activities(ctx.profile, ctx.custom, RULES, *interval)


@then(parsers.parse('är sista dagen "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    [activity] = ctx.found
    assert activity.due_date == date.fromisoformat(day)


@then('saknas "årsstämma", "årsredovisning" och "arbetsgivardeklaration"')
def _(ctx: Ctx) -> None:
    labels = {kind.label for kind in ActivityKind if kind in {a.kind for a in ctx.found}}
    assert labels == {"årsbokslut", "inkomstdeklaration"}


@then("är de 12, 4 och 1 till antalet")
def _(ctx: Ctx) -> None:
    assert [len(found) for found in ctx.vat] == [12, 4, 1]


@then("gäller de 2 första kvartal och de 6 följande månader")
def _(ctx: Ctx) -> None:
    [found] = ctx.vat
    months = [f"2027-{month:02}" for month in range(7, 13)]
    assert [a.period for a in found] == ["2027-Q1", "2027-Q2", *months]


@then(parsers.parse('infaller den "{first}", "{second}" och "{third}"'))
def _(ctx: Ctx, first: str, second: str, third: str) -> None:
    own = [a for a in ctx.found if a.kind == "egen-1"]
    assert [a.due_date.isoformat() for a in own] == [first, second, third]
    assert [(a.period, a.rule_id) for a in own] == [(day[:7], None) for day in days_of(own)]


def days_of(found: Sequence[CalendarActivity]) -> list[str]:
    return [a.due_date.isoformat() for a in found]


@then(parsers.parse('underkänns den med felet "{code}" för fältet "{name}"'))
def _(ctx: Ctx, code: str, name: str) -> None:
    assert ctx.error is not None
    assert (ctx.error.code, ctx.error.field) == (CalendarErrorCode(code), name)
    assert name in str(ctx.error)


# --- The dates of regelverk/frister.md, worked out by hand ---


def test_every_month_of_an_ordinary_company() -> None:
    found = calendar(company(vat=VatPeriod.MONTH, employer=True, preliminary_tax=True), *YEAR_2027)
    due = [
        "01-18",
        "02-12",
        "03-12",
        "04-12",
        "05-12",
        "06-14",
        "07-12",
        "08-17",
        "09-13",
        "10-12",
        "11-12",
        "12-13",
    ]
    expected = [f"2027-{day}" for day in due]
    months = [f"2026-{m}" for m in (11, 12)] + [f"2027-{m:02}" for m in range(1, 13)]
    assert days(found, ActivityKind.VAT) == dict(zip(months, expected, strict=False))
    assert days(found, ActivityKind.EMPLOYER_RETURN) == dict(
        zip(months[1:], expected, strict=False)
    )
    assert days(found, ActivityKind.PRELIMINARY_TAX) == dict(zip(months[2:], expected, strict=True))
    assert days(found, ActivityKind.EMPLOYER_PAYMENT) == {}


def test_every_month_of_a_large_company() -> None:
    profile = company(vat=VatPeriod.MONTH, employer=True, preliminary_tax=True, large=True)
    found = calendar(profile, *YEAR_2027)
    for kind in (ActivityKind.VAT, ActivityKind.EMPLOYER_RETURN):
        due = days(found, kind)
        assert (due["2026-12"], due["2027-01"], due["2027-02"], due["2027-11"]) == (
            "2027-01-26",
            "2027-02-26",
            "2027-03-30",
            "2027-12-27",
        )
    # What was withheld is paid earlier than the return is due, SFL 62 kap. 3 §.
    paid = days(found, ActivityKind.EMPLOYER_PAYMENT)
    assert (paid["2026-12"], paid["2027-01"], paid["2027-07"]) == (
        "2027-01-18",
        "2027-02-12",
        "2027-08-12",
    )
    assert days(found, ActivityKind.PRELIMINARY_TAX)["2027-08"] == "2027-08-12"


@pytest.mark.parametrize(
    ("month", "period", "vat", "vat_with_eu_trade", "income_tax", "meeting", "report"),
    [
        (12, "2026", "2027-08-17", "2027-02-26", "2027-08-02", "2027-06-30", "2027-08-02"),
        (
            4,
            "2026-05/2027-04",
            "2027-12-13",
            "2027-06-28",
            "2027-12-01",
            "2027-11-01",
            "2027-11-30",
        ),
        (
            6,
            "2025-07/2026-06",
            "2027-01-18",
            "2026-08-26",
            "2027-01-15",
            "2026-12-30",
            "2027-02-01",
        ),
        (
            8,
            "2025-09/2026-08",
            "2027-04-12",
            "2026-10-26",
            "2027-04-01",
            "2027-03-01",
            "2027-03-31",
        ),
        # Not one of the four dates: the next one applies, SFL 3 kap. 5 §.
        (
            9,
            "2025-10/2026-09",
            "2027-08-17",
            "2026-11-26",
            "2027-08-02",
            "2027-03-30",
            "2027-04-30",
        ),
        (
            2,
            "2026-03/2027-02",
            "2027-12-13",
            "2027-04-26",
            "2027-12-01",
            "2027-08-30",
            "2027-09-28",
        ),
    ],
)
def test_the_year_of_a_limited_company(
    month: int,
    period: str,
    vat: str,
    vat_with_eu_trade: str,
    income_tax: str,
    meeting: str,
    report: str,
) -> None:
    years = years_ending(month)
    found = calendar(company(vat=VatPeriod.YEAR, years=years))
    assert days(found, ActivityKind.VAT)[period] == vat
    assert days(found, ActivityKind.INCOME_TAX_RETURN)[period] == income_tax
    assert days(found, ActivityKind.ANNUAL_MEETING)[period] == meeting
    assert days(found, ActivityKind.ANNUAL_REPORT)[period] == report
    abroad = calendar(company(vat=VatPeriod.YEAR, years=years, eu_trade=True))
    assert days(abroad, ActivityKind.VAT)[period] == vat_with_eu_trade


def test_the_year_of_a_sole_trader() -> None:
    found = calendar(company(EF, vat=VatPeriod.YEAR), *YEAR_2027)
    assert [(a.kind, a.period, a.due_date.isoformat(), a.rule_id) for a in found] == [
        (ActivityKind.INCOME_TAX_RETURN, "2026", "2027-05-03", "R-FRIST-11"),
        (ActivityKind.VAT, "2026", "2027-05-12", "R-FRIST-04"),
        (ActivityKind.YEAR_END_CLOSING, "2026", "2027-06-30", "R-FRIST-14"),
    ]


def test_every_activity_names_its_rule() -> None:
    def rules_of(profile: ObligationProfile) -> dict[str, str | None]:
        return {a.kind: a.rule_id for a in calendar(profile, *YEAR_2027)}

    small = company(vat=VatPeriod.MONTH, employer=True, preliminary_tax=True)
    yearly = {
        ActivityKind.INCOME_TAX_RETURN: "R-FRIST-10",
        ActivityKind.ANNUAL_MEETING: "R-FRIST-12",
        ActivityKind.ANNUAL_REPORT: "R-FRIST-13",
    }
    assert rules_of(small) == yearly | {
        ActivityKind.VAT: "R-FRIST-01",
        ActivityKind.EMPLOYER_RETURN: "R-FRIST-07",
        ActivityKind.PRELIMINARY_TAX: "R-FRIST-09",
    }
    assert rules_of(replace(small, large_taxpayer=always(True))) == yearly | {
        ActivityKind.VAT: "R-FRIST-02",
        ActivityKind.EMPLOYER_RETURN: "R-FRIST-08",
        ActivityKind.EMPLOYER_PAYMENT: "R-FRIST-08",
        ActivityKind.PRELIMINARY_TAX: "R-FRIST-09",
    }
    assert rules_of(company(vat=VatPeriod.QUARTER))[ActivityKind.VAT] == "R-FRIST-03"
    assert rules_of(company(vat=VatPeriod.YEAR))[ActivityKind.VAT] == "R-FRIST-05"
    abroad = company(vat=VatPeriod.YEAR, eu_trade=True)
    assert rules_of(abroad)[ActivityKind.VAT] == "R-FRIST-06"


# --- Preliminary tax, SFL 62 kap. 4 § ---


@pytest.mark.parametrize(
    ("start", "end", "first"),
    [
        ("2026-01-01", "2026-12-31", "2026-02"),
        ("2026-07-01", "2027-06-30", "2026-08"),
        ("2026-10-01", "2027-09-30", "2027-02"),  # counted as January to December 2027
        ("2026-07-01", "2027-12-31", "2026-08"),
    ],
)
def test_the_first_payment_is_in_the_second_month_of_the_tax_year(
    start: str, end: str, first: str
) -> None:
    founded, closed = date.fromisoformat(start), date.fromisoformat(end)
    year = FinancialYear(founded, closed, AB, YearDeviation.STARTED)
    following = years_ending(year.end.month, first=year.end.year + 1)
    profile = company(years=[year, *following], preliminary_tax=True)
    assert min(days(calendar(profile), ActivityKind.PRELIMINARY_TAX)) == first


def test_preliminary_tax_is_paid_every_month_when_the_year_changes() -> None:
    longer = FinancialYear(date(2026, 1, 1), date(2027, 3, 31), AB, YearDeviation.CHANGED)
    years = [*years_ending(12)[:1], longer, *years_ending(3, first=2028)]
    found = calendar(company(years=years, preliminary_tax=True))
    months = sorted(days(found, ActivityKind.PRELIMINARY_TAX))
    assert months == [f"{year}-{month:02}" for year in (2026, 2027, 2028) for month in range(1, 13)]


def test_the_last_payment_is_in_the_month_after_the_tax_year() -> None:
    last = FinancialYear(date(2027, 1, 1), date(2027, 4, 30), AB, YearDeviation.CEASED)
    profile = company(years=[*years_ending(12)[:2], last], preliminary_tax=True)
    months = sorted(days(calendar(profile), ActivityKind.PRELIMINARY_TAX))
    assert months[-6:] == [f"2026-{m}" for m in (12,)] + [f"2027-0{m}" for m in range(1, 6)]


# --- Facts that change ---


def switching(before: VatPeriod, after: VatPeriod, day: date) -> ObligationProfile:
    return replace(company(), vat_periods=(*always(before), Dated(day, after)))


def test_an_employer_until_a_day_has_no_later_returns() -> None:
    until = (*always(True), Dated(date(2027, 7, 1), False))
    found = calendar(replace(company(), is_employer=until))
    assert max(days(found, ActivityKind.EMPLOYER_RETURN)) == "2027-06"


def test_an_employer_for_a_part_of_a_month_reports_that_month() -> None:
    dates = (*always(False), Dated(date(2027, 3, 20), True), Dated(date(2027, 5, 2), False))
    found = calendar(replace(company(), is_employer=dates))
    assert sorted(days(found, ActivityKind.EMPLOYER_RETURN)) == ["2027-03", "2027-04", "2027-05"]


def test_a_company_registered_for_vat_within_a_quarter_reports_that_quarter() -> None:
    found = calendar(switching(VatPeriod.NONE, VatPeriod.QUARTER, date(2027, 2, 15)))
    assert min(days(found, ActivityKind.VAT)) == "2027-Q1"


def test_a_company_that_leaves_vat_within_a_quarter_reports_that_quarter() -> None:
    found = calendar(switching(VatPeriod.QUARTER, VatPeriod.NONE, date(2027, 8, 10)))
    assert max(days(found, ActivityKind.VAT)) == "2027-Q3"


def test_eu_trade_counts_only_while_vat_is_reported_for_the_year() -> None:
    by_month = switching(VatPeriod.YEAR, VatPeriod.MONTH, date(2027, 7, 1))
    for day, rule_id in ((date(2027, 9, 1), "R-FRIST-05"), (date(2027, 6, 30), "R-FRIST-06")):
        abroad = (*always(False), Dated(day, True))
        found = calendar(replace(by_month, eu_trade=abroad))
        [year] = [a for a in found if (a.kind, a.period) == (ActivityKind.VAT, "2027")]
        assert year.rule_id == rule_id


def test_the_size_can_change_with_the_year() -> None:
    size = (*always(False), Dated(date(2027, 1, 1), True))
    profile = replace(company(vat=VatPeriod.MONTH), large_taxpayer=size)
    due = days(calendar(profile), ActivityKind.VAT)
    assert (due["2026-12"], due["2027-01"]) == ("2027-02-12", "2027-02-26")


@pytest.mark.parametrize(
    ("before", "month", "last"),
    [(VatPeriod.QUARTER, 4, "2027-Q2"), (VatPeriod.YEAR, 12, "2027")],
)
def test_a_company_that_grows_can_change_to_monthly_vat_within_a_period(
    before: VatPeriod, month: int, last: str
) -> None:
    day = date(2027, 5, 1)
    profile = replace(
        switching(before, VatPeriod.MONTH, day),
        financial_years=tuple(years_ending(month)),
        large_taxpayer=(*always(False), Dated(day, True)),
    )
    due = days(calendar(profile), ActivityKind.VAT)
    assert last in due
    assert due["2027-05"] == "2027-06-28"


# --- What is missing is never guessed ---


@pytest.mark.parametrize(
    "name", ["vat_periods", "is_employer", "has_preliminary_tax", "large_taxpayer", "eu_trade"]
)
@pytest.mark.parametrize("known_from", [None, date(2027, 1, 1)])
def test_a_missing_fact_is_named(name: str, known_from: date | None) -> None:
    profile = company(vat=VatPeriod.YEAR, employer=True)
    known = getattr(profile, name)[0].value
    facts = () if known_from is None else (Dated(known_from, known),)
    changed: dict[str, tuple[Dated[bool], ...]] = {name: facts}
    with pytest.raises(CalendarError) as caught:
        calendar(replace(profile, **changed), date(2026, 6, 1), date(2027, 12, 31))
    assert (caught.value.code, caught.value.field) == (CalendarErrorCode.INCOMPLETE_PROFILE, name)


def test_a_fact_that_decides_nothing_may_be_missing() -> None:
    profile = replace(company(vat=VatPeriod.QUARTER), eu_trade=())
    assert days(calendar(profile), ActivityKind.VAT)


def test_a_new_company_owes_nothing_from_before_its_first_year() -> None:
    founded = date(2027, 3, 16)
    first = FinancialYear(founded, date(2027, 12, 31), AB, YearDeviation.STARTED)
    known = company(vat=VatPeriod.MONTH, employer=True, years=[first])
    profile = replace(
        known,
        vat_periods=(Dated(founded, VatPeriod.MONTH),),
        is_employer=(Dated(founded, True),),
        has_preliminary_tax=(Dated(founded, False),),
        large_taxpayer=(Dated(founded, False),),
    )
    found = calendar(profile, *YEAR_2027)
    assert min(days(found, ActivityKind.VAT)) == "2027-03"
    assert min(days(found, ActivityKind.EMPLOYER_RETURN)) == "2027-03"


def test_the_financial_years_must_reach_the_last_day() -> None:
    profile = company(years=years_ending(12)[:2])  # 2025 and 2026
    for start, end in ((date(2026, 6, 1), date(2027, 1, 1)), YEAR_2027):
        with pytest.raises(CalendarError) as caught:
            calendar(profile, start, end)
        assert caught.value.field == "financial_years"
    assert calendar(profile, date(2026, 1, 1), date(2026, 12, 31))
    with pytest.raises(CalendarError):
        calendar(replace(profile, financial_years=()))


def test_an_earlier_year_with_deadlines_must_not_be_missing() -> None:
    profile = company(years=years_ending(12, first=2027))
    with pytest.raises(CalendarError) as caught:
        calendar(profile, *YEAR_2027)
    assert caught.value.field == "financial_years"
    # The last deadline for 2026 is the yearly VAT, 17 August 2027.
    with pytest.raises(CalendarError):
        calendar(profile, date(2027, 8, 17), date(2027, 12, 31))
    assert calendar(profile, date(2027, 8, 18), date(2028, 12, 31))


def test_a_business_that_ceased_still_has_its_last_deadlines() -> None:
    last = FinancialYear(date(2027, 1, 1), date(2027, 4, 30), AB, YearDeviation.CEASED)
    found = calendar(company(years=[*years_ending(12)[:2], last], vat=VatPeriod.MONTH))
    assert max(days(found, ActivityKind.VAT)) == "2027-04"
    assert days(found, ActivityKind.INCOME_TAX_RETURN)["2027-01/2027-04"] == "2027-12-01"


@pytest.mark.parametrize("vat", [VatPeriod.QUARTER, VatPeriod.YEAR])
def test_no_deadline_is_guessed_for_a_large_company_without_monthly_vat(vat: VatPeriod) -> None:
    # The rule file has no deadline for it: above 40 mnkr VAT is reported every month.
    with pytest.raises(CalendarError) as caught:
        calendar(company(vat=vat, large=True))
    assert caught.value.field == "vat_periods"


# --- Custom activities ---


def custom_days(first: str, interval: Interval, last: str | None = None) -> list[str]:
    own = CustomActivity(
        "egen",
        "Något",
        date.fromisoformat(first),
        interval,
        date.fromisoformat(last) if last else None,
    )
    return days_of(activities(company(EF), [own], RULES, date(2026, 1, 1), date(2028, 12, 31)))


def test_custom_activities_keep_their_day_also_on_a_holiday() -> None:
    def own(first: str, interval: Interval, last: str | None = None) -> list[str]:
        statutory = days_of(calendar(company(EF)))
        return list((Counter(custom_days(first, interval, last)) - Counter(statutory)).elements())

    quarterly = own("2027-01-31", Interval.QUARTER, "2027-10-31")  # Sunday, Saturday, ...
    assert quarterly == ["2027-01-31", "2027-04-30", "2027-07-31", "2027-10-31"]
    assert own("2028-02-29", Interval.YEAR) == ["2028-02-29"]
    assert own("2026-05-01", Interval.YEAR) == ["2026-05-01", "2027-05-01", "2028-05-01"]
    assert own("2027-03-30", Interval.MONTH, "2027-05-29") == ["2027-03-30", "2027-04-30"]


def test_a_custom_activity_cannot_pose_as_a_statutory_one() -> None:
    own = CustomActivity(ActivityKind.VAT.value, "Moms", date(2027, 1, 1), Interval.MONTH)
    with pytest.raises(ValueError, match="id"):
        activities(company(), [own], RULES, *YEAR_2027)


# --- Invariants ---

SWITCHES = st.dates(date(2026, 1, 1), date(2028, 6, 30))


@st.composite
def profiles(draw: st.DrawFn) -> ObligationProfile:
    form = draw(st.sampled_from(CompanyForm))
    month = 12 if form == EF else draw(st.integers(1, 12))
    large = draw(st.booleans())
    kinds = [VatPeriod.NONE, VatPeriod.MONTH] if large else list(VatPeriod)
    before, after = draw(st.sampled_from(kinds)), draw(st.sampled_from(kinds))

    def yes_or_no() -> tuple[Dated[bool], ...]:
        day = draw(SWITCHES)
        return (*always(draw(st.booleans())), Dated(day, draw(st.booleans())))

    return ObligationProfile(
        company_form=form,
        financial_years=tuple(years_ending(month, form)),
        vat_periods=(*always(before), Dated(draw(SWITCHES), after)),
        is_employer=yes_or_no(),
        has_preliminary_tax=yes_or_no(),
        eu_trade=yes_or_no(),
        large_taxpayer=always(large),
    )


OWN = [
    CustomActivity("egen-1", "Underlag", date(2026, 1, 31), Interval.MONTH),
    CustomActivity("egen-2", "Försäkring", date(2026, 4, 3), Interval.YEAR, date(2027, 4, 3)),
]


@for_all(profiles())
def test_statutory_days_are_weekdays_and_every_period_comes_once(
    profile: ObligationProfile,
) -> None:
    found = activities(profile, OWN, RULES, date(2026, 1, 1), date(2028, 12, 31))
    assert all(next_weekday(a.due_date) == a.due_date for a in found if a.rule_id)
    assert max(Counter((a.kind, a.period) for a in found).values()) == 1
    assert [a.due_date for a in found] == sorted(a.due_date for a in found)
    assert found == activities(profile, OWN, RULES, date(2026, 1, 1), date(2028, 12, 31))


@for_all(profiles(), st.lists(st.dates(date(2026, 1, 2), date(2028, 12, 30)), max_size=3))
def test_adjacent_intervals_add_up_to_the_whole(
    profile: ObligationProfile, cuts: list[date]
) -> None:
    start, end = date(2026, 1, 1), date(2028, 12, 31)
    whole = activities(profile, OWN, RULES, start, end)
    edges = [start, *sorted(set(cuts)), end + DAY]
    parts = [
        activity
        for first, following in pairwise(edges)
        for activity in activities(profile, OWN, RULES, first, following - DAY)
    ]
    assert parts == whole


@for_all(st.integers(1, 12))
def test_every_period_has_its_activities(month: int) -> None:
    years = years_ending(month)
    profile = company(years=years, vat=VatPeriod.MONTH, employer=True)
    found = calendar(profile, date(2026, 1, 1), date(2028, 12, 31))
    months = {f"{year}-{m:02}" for year in (2026, 2027) for m in range(1, 13)}
    for kind in (ActivityKind.VAT, ActivityKind.EMPLOYER_RETURN):
        assert months <= days(found, kind).keys()
    names = {
        f"{end}" if month == 12 else f"{end - 1}-{month + 1:02}/{end}-{month:02}"
        for end in (2026, 2027)
    }
    yearly = [ActivityKind.INCOME_TAX_RETURN, ActivityKind.ANNUAL_MEETING]
    for kind in (*yearly, ActivityKind.ANNUAL_REPORT):
        assert names <= days(found, kind).keys()
    quarterly = calendar(replace(profile, vat_periods=always(VatPeriod.QUARTER)))
    quarters = {f"{year}-Q{n}" for year in (2026, 2027) for n in range(1, 5)}
    assert quarters <= days(quarterly, ActivityKind.VAT).keys()


@for_all(st.integers(1, 12))
def test_preliminary_tax_is_paid_every_month(month: int) -> None:
    profile = company(years=years_ending(month), preliminary_tax=True)
    months = sorted(days(calendar(profile, *YEAR_2027), ActivityKind.PRELIMINARY_TAX))
    assert months == [f"2027-{m:02}" for m in range(1, 13)]


def test_the_interval_must_not_be_backwards() -> None:
    with pytest.raises(ValueError):
        calendar(company(), date(2027, 2, 1), date(2027, 1, 31))


# --- Reconciliation ---


@for_all(
    st.sets(st.builds(Period, st.integers(2026, 2028), st.integers(1, 12))),
    st.booleans(),
    st.dates(date(2026, 1, 1), date(2028, 12, 31)),
)
def test_each_month_is_reconciled_once_by_the_end_of_the_next(
    months: set[Period], employer: bool, last: date
) -> None:
    profile = company(vat=VatPeriod.QUARTER, employer=employer)
    ordinary = activities(profile, [], RULES, date(2026, 1, 1), last)
    found = activities(profile, [], RULES, date(2026, 1, 1), last, sorted(months))
    added = [a for a in found if a.kind == ActivityKind.RECONCILIATION]
    assert [a for a in found if a not in added] == ordinary
    ends = {month: month_start(month.year * 12 + month.month + 1) - DAY for month in months}
    assert {(a.period, a.due_date) for a in added} == {
        (str(month), end) for month, end in ends.items() if end <= last
    }
    assert len(added) == len({a.period for a in added})
    assert all(a.rule_id is None for a in added)
