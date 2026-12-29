"""The calendar of a company for Claude: what is due, what is done, and the company's own.

The days come from ``ledger/calendar.py`` at every call. Only what people add is saved:
marks, own days, links to cases and the company's own activities. The endpoints below
``/api/kalender`` do the work, and the tools pass on to them.
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, fields, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from functools import cached_property
from itertools import pairwise
from typing import Annotated, Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import Depends, Query
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, RowMapping, text

from my_accountant.api.access import Member, current_member, tenant_connection, tenant_router
from my_accountant.db.copy import LedgerCopy
from my_accountant.db.rows import query_all
from my_accountant.ledger import calendar
from my_accountant.ledger.calendar import (
    ActivityKind,
    CalendarError,
    CustomActivity,
    Interval,
    ObligationProfile,
)
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.ledger.periods import Period as Month
from my_accountant.ledger.reconciliation import ReconciliationAccount
from my_accountant.mcp.onboarding_tools import Fact
from my_accountant.mcp.server import READS, WRITES, CallId, call_api
from my_accountant.memory.cases import CaseBank, CaseStatus
from my_accountant.memory.profile import (
    PROFILE_FIELDS,
    CompanyProfile,
    Dated,
    ProfileError,
    ProfileStore,
)
from my_accountant.memory.reconciliations import ReconciliationStore
from my_accountant.memory.reconciliations import Status as Reconciled
from my_accountant.rules.package import RuleError, RulePackage, package_for

AHEAD = timedelta(days=90)
LATELY = timedelta(days=30)
YEARS_AHEAD = 3
_DAY = timedelta(days=1)
_SWEDEN = ZoneInfo("Europe/Stockholm")


class Status(StrEnum):
    COMING = "kommande"
    OVERDUE = "försenad"
    DONE = "klar"


class IntervalName(StrEnum):
    """The names of the members are those of ``Interval``."""

    MONTH = "månad"
    QUARTER = "kvartal"
    YEAR = "år"

    @property
    def interval(self) -> Interval:
        return Interval[self.name]


class CalendarProblem(StrEnum):
    INCOMPLETE_PROFILE = "INCOMPLETE_PROFILE"
    UNKNOWN_ROW = "UNKNOWN_ROW"
    AMBIGUOUS_ROW = "AMBIGUOUS_ROW"
    INVALID_DATE = "INVALID_DATE"
    NAME_TAKEN = "NAME_TAKEN"
    NOTHING_TO_CHANGE = "NOTHING_TO_CHANGE"
    STATUTORY_ACTIVITY = "STATUTORY_ACTIVITY"
    RECONCILED = "RECONCILED"


@dataclass(frozen=True, slots=True)
class Refusal:
    code: CalendarProblem
    message: str


class CalendarRefused(ValueError):
    """Why nothing is shown or changed, in Swedish."""

    def __init__(self, *errors: Refusal, hint: str = "") -> None:
        super().__init__("; ".join(error.message for error in errors) + hint)
        self.errors = errors


def _refuse(code: CalendarProblem, message: str) -> CalendarRefused:
    return CalendarRefused(Refusal(code, message))


def reconciled(row: Row) -> Refusal:
    """Why a reconciliation cannot be undone in the calendar."""
    return Refusal(
        CalendarProblem.RECONCILED,
        f"avstämningen för {row.period} är godkänd. Ta tillbaka godkännandet med"
        " godkann_avstamning i stället",
    )


def _incomplete(problems: Mapping[Fact, str]) -> CalendarRefused:
    return CalendarRefused(
        *(
            Refusal(CalendarProblem.INCOMPLETE_PROFILE, f"{fact}: {problem}")
            for fact, problem in problems.items()
        ),
        hint=". Fråga användaren och lägg in det som saknas: börja med visa_bolagsuppgifter",
    )


# --- The company's own activities ---


@dataclass(frozen=True, slots=True)
class _Stretch:
    """The days when an activity is the same. A change begins a new stretch."""

    valid_from: date
    name: str
    interval: Interval
    first_due: date
    """Every day is counted from it, so that the 31st is not lost in a short month."""
    last_due: date | None

    def applies_on(self, day: date) -> bool:
        return self.valid_from <= day and (self.last_due is None or day <= self.last_due)

    def until(self, day: date) -> _Stretch:
        """The same, with nothing from the day on."""
        last = day - _DAY
        return replace(self, last_due=min(last, self.last_due or last))


def _stretches(rows: Iterable[RowMapping]) -> dict[str, list[_Stretch]]:
    """What the changes add up to, by activity. The last one decides from its first day."""
    found: dict[str, list[_Stretch]] = defaultdict(list)
    for row in rows:
        start: date = row["valid_from"]
        activity = str(row["activity_id"])
        found[activity] = [s.until(start) for s in found[activity] if s.valid_from < start]
        if not row["ended"]:
            found[activity].append(
                _Stretch(
                    start,
                    row["name"],
                    Interval(row["interval"]),
                    row["first_due"],
                    row["last_due"],
                )
            )
    return found


def _same(name: str) -> str:
    """Names that only differ in this would be mixed up by a person."""
    return " ".join(name.split()).casefold()


_LABELS = {_same(kind.label): kind for kind in ActivityKind}


# --- Financial years ---


def _value_on[T](facts: Sequence[Dated[T]], day: date) -> T | None:
    return next((fact.value for fact in reversed(facts) if fact.valid_from <= day), None)


def _month_end(month: int, day: date) -> date:
    """The last day of the calendar month, the first time from ``day``."""
    year = day.year + (month < day.month)
    return date(year + month // 12, month % 12 + 1, 1) - _DAY


def financial_years(
    fetched: Sequence[FinancialYear], profile: CompanyProfile, first: date, last: date
) -> tuple[list[FinancialYear], list[FinancialYear]]:
    """The years that the deadlines from ``first`` to ``last`` need, and which are computed.

    Fortnox decides. What it does not have follows from the month in the profile.
    """
    form = profile.company_form

    def month_on(day: date) -> int:
        month = _value_on(profile.year_end_month, day)
        if month is None:
            raise _incomplete({Fact.YEAR_END_MONTH: f"uppgiften saknas för {day}"})
        return month

    def year_before(start: date) -> FinancialYear:
        return FinancialYear(start.replace(year=start.year - 1), start - _DAY, form)

    years = _latest_in_a_row(fetched)
    if not years:
        years = [year_before(_month_end(month_on(first), first) + _DAY)]
    elif years[-1].deviation != YearDeviation.CEASED:
        end = years[-1].end
        month = _value_on(profile.year_end_month, end)
        if month not in (None, end.month):
            problem = f"räkenskapsåret i Fortnox slutar {end}, men uppgiften säger månad {month}"
            raise _incomplete({Fact.YEAR_END_MONTH: problem})
    while years[-1].end < last and years[-1].deviation != YearDeviation.CEASED:
        start = years[-1].end + _DAY
        end = _month_end(month_on(max(start, first)), start)
        whole = end + _DAY == start.replace(year=start.year + 1)
        deviation = None if whole else YearDeviation.CHANGED
        years.append(FinancialYear(start, end, form, deviation))
    # A deadline can come more than a year after the end of its financial year.
    while years[0].start.year > first.year - 2 and years[0].deviation != YearDeviation.STARTED:
        years.insert(0, year_before(years[0].start))
    return years, [year for year in years if year not in fetched]


def _months_of(period: str) -> list[Month]:
    """The months of a period of a ``CalendarActivity``."""
    first, end = period.partition("/")[0], _period_end(period)
    if quarter := re.fullmatch(r"(\d{4})-Q(\d)", first):
        month = int(quarter[1]) * 12 + int(quarter[2]) * 3 - 3
    else:
        year, _, number = first.partition("-")
        month = int(year) * 12 + int(number or 1) - 1
    return [Month(m // 12, m % 12 + 1) for m in range(month, end.year * 12 + end.month)]


def _latest_in_a_row(years: Sequence[FinancialYear]) -> list[FinancialYear]:
    gaps = [i for i, (a, b) in enumerate(pairwise(years), 1) if b.start != a.end + _DAY]
    return list(years[gaps[-1] :] if gaps else years)


def _period_end(period: str) -> date:
    """The last day of a period of a ``CalendarActivity``."""
    last = period.rpartition("/")[2]
    if quarter := re.fullmatch(r"(\d{4})-Q(\d)", last):
        year, month = int(quarter[1]), int(quarter[2]) * 3
    else:
        year, _, number = last.partition("-")
        year, month = int(year), int(number or 12)
    return _month_end(month, date(year, 1, 1))


# --- The calendar ---


@dataclass(frozen=True, slots=True)
class Mark:
    done: bool
    by: str
    at: datetime


@dataclass(frozen=True, slots=True)
class LinkedCase:
    number: int
    title: str
    status: CaseStatus


@dataclass(frozen=True, slots=True)
class OwnDay:
    day: date
    reason: str


@dataclass(frozen=True, slots=True)
class Reconciliations:
    """How far the reconciliation of a month has come. Computed at every call."""

    accounts: tuple[tuple[ReconciliationAccount, Reconciled], ...]
    approved: Mark | None
    """The last approval, when every account is approved."""

    @property
    def remaining(self) -> list[tuple[ReconciliationAccount, Reconciled]]:
        return [each for each in self.accounts if each[1] != Reconciled.APPROVED]

    def __str__(self) -> str:
        done = len(self.accounts) - len(self.remaining)
        return f"{done} av {len(self.accounts)} klara"


@dataclass(frozen=True, slots=True)
class Row:
    """An activity in one period, with everything that is known about it."""

    code: str
    kind: str
    name: str
    period: str
    ordinary_day: date
    own_day: OwnDay | None
    rule_id: str | None
    status: Status
    mark: Mark | None
    """Who marked it as done, and None if it is not."""
    cases: tuple[LinkedCase, ...]
    reconciliations: Reconciliations | None = None
    """For a reconciliation."""
    not_reconciled: tuple[str, ...] = ()
    """For VAT: the months in the period that have ended but are not approved."""

    @property
    def day(self) -> date:
        """The day that applies."""
        return self.own_day.day if self.own_day else self.ordinary_day

    @property
    def key(self) -> tuple[str, str]:
        return self.kind, self.period

    @property
    def is_reconciled(self) -> bool:
        """Done because everything is approved, so it cannot be undone here."""
        return self.reconciliations is not None and self.reconciliations.approved is not None


@dataclass(frozen=True, slots=True)
class View:
    today: date
    computed_from: date
    rows: tuple[Row, ...]
    computed_years: tuple[FinancialYear, ...]
    """The financial years behind the rows that are not in Fortnox."""


class CompanyCalendar:
    """The calendar of the tenant of the given transaction."""

    def __init__(self, conn: Connection, now: datetime) -> None:
        self._conn = conn
        self._now = now
        self.today = now.astimezone(_SWEDEN).date()
        self._last = date(self.today.year + YEARS_AHEAD, 12, 31)

    # --- Reading ---

    def view(self, start: date | None = None, end: date | None = None) -> View:
        """What is due from ``start`` to ``end``.

        Without ``start``: from today, with everything overdue and what was done lately.
        """
        first = start or self.today
        last = end or max(first, self.today) + AHEAD
        if last < first:
            raise _refuse(CalendarProblem.INVALID_DATE, f"till är {last}, före {first}")
        if last > self._last:
            raise _refuse(
                CalendarProblem.INVALID_DATE, f"kalendern räcker till och med {self._last}"
            )
        rows = [
            row
            for row in self.rows()
            if first <= row.day <= last or (start is None and self._is_current(row))
        ]
        ends = [_period_end(row.period) for row in rows if row.rule_id]
        years = [y for y in self._years[1] if any(y.start <= end <= y.end for end in ends)]
        return View(self.today, self._first, tuple(rows), tuple(years))

    def _is_current(self, row: Row) -> bool:
        if row.mark:
            return self.today - row.mark.at.astimezone(_SWEDEN).date() <= LATELY
        return row.status == Status.OVERDUE

    def rows(self) -> list[Row]:
        """Every activity that the calendar reaches, with what is overdue first."""
        marks, own_days, links = self._marks(), self._own_days(), self._links()
        found: list[Row] = []
        for kind, name, activity in self._activities:
            key = kind, activity.period
            reconciliations = None
            if kind == ActivityKind.RECONCILIATION:
                reconciliations = self._reconciliations[activity.period]
            approved = reconciliations.approved if reconciliations else None
            mark = approved or marks.get(key)
            own_day = own_days.get(key)
            day = own_day.day if own_day else activity.due_date
            status = Status.OVERDUE if day < self.today else Status.COMING
            found.append(
                Row(
                    self._code(*key),
                    kind,
                    name,
                    activity.period,
                    activity.due_date,
                    own_day,
                    activity.rule_id,
                    Status.DONE if mark else status,
                    mark,
                    tuple(links.get(key, ())),
                    reconciliations,
                    self._not_reconciled(activity.period) if kind == ActivityKind.VAT else (),
                )
            )
        return sorted(found, key=lambda r: (r.status != Status.OVERDUE, r.day, r.name, r.period))

    def history(self, code: str) -> tuple[Mark, ...]:
        """Every time the row was marked as done or not, oldest first."""
        [row] = self._find([code])
        query = "SELECT * FROM calendar_marks WHERE kind = :kind AND period = :period"
        found = self._select(query, kind=row.kind, period=row.period)
        return tuple(Mark(r["done"], r["by"], r["at"]) for r in found)

    # --- Changing ---

    def mark(self, codes: Sequence[str], done: bool, by: str) -> tuple[list[Row], list[Row]]:
        """Mark the rows, all or none. Answers which were changed and which already were so."""
        self._lock()
        rows = self._find(codes)
        changed = [row for row in rows if (row.mark is not None) != done]
        if approved := [row for row in changed if row.is_reconciled]:
            raise CalendarRefused(*map(reconciled, approved))
        for row in changed:
            self._add("calendar_marks", by, kind=row.kind, period=row.period, done=done)
        after = {row.key: row for row in self.rows()}
        return (
            [after[row.key] for row in changed],
            [after[row.key] for row in rows if row not in changed],
        )

    def set_own_day(
        self, activity: str, period: str, day: date | None, reason: str, by: str
    ) -> Row:
        self._lock()
        kind, period = self._occasion(activity, period).key
        self._add("calendar_own_days", by, kind=kind, period=period, day=day, reason=reason)
        return self._row(kind, period)

    def link_case(self, activity: str, period: str, number: int, linked: bool, by: str) -> Row:
        self._lock()
        kind, period = self._occasion(activity, period).key
        if CaseBank(self._conn).get(number) is None:
            raise LookupError(f"ärende {number} finns inte")
        self._add("calendar_cases", by, kind=kind, period=period, case_number=number, linked=linked)
        return self._row(kind, period)

    def add_activity(
        self, name: str, first_due: date, interval: Interval, last_due: date | None, by: str
    ) -> tuple[str, list[date]]:
        """Add an activity of the company's own. Answers its name and next days."""
        self._lock()
        if first_due < self._first:
            raise _refuse(
                CalendarProblem.INVALID_DATE,
                f"första dagen är {first_due}, men kalendern börjar {self._first}",
            )
        if last_due and last_due < first_due:
            raise _refuse(
                CalendarProblem.INVALID_DATE, f"sista datum är {last_due}, före {first_due}"
            )
        kind = str(uuid4())
        self._require_free(name, kind)
        self._begin(kind, _Stretch(first_due, name.strip(), interval, first_due, last_due), by)
        return name.strip(), self._coming(kind)

    def edit_activity(
        self,
        activity: str,
        start: date,
        name: str | None,
        interval: Interval | None,
        next_due: date | None,
        by: str,
    ) -> tuple[str, list[date]]:
        """Change an activity of the company's own from a day. What was before is left."""
        self._lock()
        kind = self._own_kind(activity)
        if name is None and interval is None and next_due is None:
            raise _refuse(CalendarProblem.NOTHING_TO_CHANGE, "ange vad som ska ändras")
        if name is not None:
            self._require_free(name, kind)
        stretches = self._custom[kind]
        now = next((s for s in stretches if s.applies_on(start)), None)
        later = [s for s in stretches if s.valid_from > start]
        ended = now is None and not later
        old = now or (later[0] if later else stretches[-1])
        new_name = (name or old.name).strip()
        if next_due is not None:
            self._check_next(kind, start, next_due)
            last_due = None if ended else stretches[-1].last_due
            if last_due and last_due < next_due:
                raise _refuse(
                    CalendarProblem.INVALID_DATE,
                    f"nasta_datum är {next_due}, men aktiviteten slutar {last_due}",
                )
            changed = [_Stretch(start, new_name, interval or old.interval, next_due, last_due)]
        elif ended:
            raise _refuse(
                CalendarProblem.INVALID_DATE,
                f"aktiviteten är avslutad {start}: ange nasta_datum för att börja igen",
            )
        elif interval is not None:
            raise _refuse(CalendarProblem.INVALID_DATE, "ange nasta_datum för det nya intervallet")
        else:
            # Only the name: what is planned for later stays, by its new name.
            first = [replace(now, valid_from=start)] if now else []
            changed = [replace(s, name=new_name) for s in first + later]
        for stretch in changed:
            self._begin(kind, stretch, by)
        return new_name, self._coming(kind)

    def _check_next(self, kind: str, start: date, next_due: date) -> None:
        if next_due < max(start, self._first):
            raise _refuse(
                CalendarProblem.INVALID_DATE,
                f"nasta_datum är {next_due}, före {max(start, self._first)}",
            )
        # One period has one day, since the period is what a mark is saved for.
        for other, _, activity in self._activities:
            earlier = other == kind and activity.due_date < start
            if earlier and _period_end(activity.period) >= next_due:
                raise _refuse(
                    CalendarProblem.INVALID_DATE,
                    f"{activity.period} har redan en dag, {activity.due_date}: välj ett"
                    " nasta_datum i en senare månad",
                )

    def end_activity(self, activity: str, start: date, by: str) -> tuple[str, list[date]]:
        """No more days of an activity of the company's own, from ``start``."""
        self._lock()
        kind = self._own_kind(activity)
        name = self._custom[kind][-1].name
        self._save_activity(by, activity_id=UUID(kind), valid_from=start, ended=True)
        return name, self._coming(kind)

    def _coming(self, kind: str) -> list[date]:
        """The next days of an activity, at most three."""
        return [r.day for r in self.rows() if r.kind == kind and r.day >= self.today][:3]

    def _begin(self, kind: str, stretch: _Stretch, by: str) -> None:
        values = {field.name: getattr(stretch, field.name) for field in fields(stretch)}
        self._save_activity(by, activity_id=UUID(kind), ended=False, **values)

    def _save_activity(self, by: str, **values: object) -> None:
        self._add("calendar_activities", by, **values)
        self.__dict__.pop("_custom", None)
        self.__dict__.pop("_activities", None)

    # --- Finding ---

    def _find(self, codes: Sequence[str]) -> list[Row]:
        """The rows of the codes, each once and in the same order."""
        by_code: dict[str, list[Row]] = defaultdict(list)
        for row in self.rows():
            by_code[row.code].append(row)
        wanted = list(dict.fromkeys(code.strip().upper() for code in codes))
        problems = [
            Refusal(
                CalendarProblem.AMBIGUOUS_ROW if by_code.get(code) else CalendarProblem.UNKNOWN_ROW,
                f"koden {code} "
                + ("gäller flera aktiviteter" if by_code.get(code) else "finns inte i kalendern"),
            )
            for code in wanted
            if len(by_code.get(code, ())) != 1
        ]
        if problems:
            raise CalendarRefused(*problems)
        return [by_code[code][0] for code in wanted]

    def _kind(self, name: str) -> str:
        wanted = _same(name)
        if wanted in _LABELS:
            return _LABELS[wanted]
        if own := self._custom_kind(name):
            return own
        raise LookupError(f"aktiviteten {name} finns inte i kalendern")

    def _custom_kind(self, name: str) -> str | None:
        for kind, stretches in self._custom.items():
            if _same(name) in {_same(stretch.name) for stretch in stretches}:
                return kind
        return None

    def _own_kind(self, name: str) -> str:
        # The company's own first: it can have been there before what now has the same name.
        named = (k for k, own in self._custom.items() if own and _same(own[-1].name) == _same(name))
        kind = next(named, None) or self._kind(name)
        if kind == ActivityKind.RECONCILIATION:
            raise _refuse(
                CalendarProblem.STATUTORY_ACTIVITY,
                "avstämningen följer kontona som stäms av. Ändra eller avsluta dem med"
                " satt_avstamningskonto. Här kan den bara få en egen dag",
            )
        if kind in set(ActivityKind):
            raise _refuse(
                CalendarProblem.STATUTORY_ACTIVITY,
                f"{ActivityKind(kind).label} följer lagen och bolagets uppgifter. Den kan inte"
                " ändras eller avslutas, bara få en egen dag",
            )
        return kind

    def _require_free(self, name: str, kind: str) -> None:
        try:
            taken = self._kind(name)
        except LookupError:
            return
        if taken != kind:
            raise _refuse(
                CalendarProblem.NAME_TAKEN,
                f"det finns redan en aktivitet som heter {name}. Ändra den, eller välj ett"
                " annat namn",
            )

    def _occasion(self, activity: str, period: str) -> Row:
        return self._row(self._kind(activity), period.strip().upper(), activity)

    def _row(self, kind: str, period: str, name: str = "aktiviteten") -> Row:
        for row in self.rows():
            if row.key == (kind, period):
                return row
        raise LookupError(f"{name} har inget tillfälle för {period} i kalendern")

    # --- What the days follow from ---

    @cached_property
    def _profile(self) -> CompanyProfile:
        profile = ProfileStore(self._conn).current()
        if profile is None:
            mandatory = [fact for fact in Fact if PROFILE_FIELDS[fact.field].mandatory]
            raise _incomplete(dict.fromkeys(mandatory, "uppgiften saknas"))
        return profile

    @cached_property
    def _first(self) -> date:
        """The first day that anything is known about the company."""
        return min(
            getattr(self._profile, name)[0].valid_from
            for name, field in PROFILE_FIELDS.items()
            if field.changes_over_time
        )

    @cached_property
    def _years(self) -> tuple[list[FinancialYear], list[FinancialYear]]:
        fetched = LedgerCopy(self._conn).financial_years()
        return financial_years(fetched, self._profile, self._first, self._last)

    @cached_property
    def _custom(self) -> dict[str, list[_Stretch]]:
        return _stretches(self._select("SELECT * FROM calendar_activities"))

    @cached_property
    def _activities(self) -> list[tuple[str, str, calendar.CalendarActivity]]:
        """Every activity with its kind and name, from the first day to the last."""
        stretches = {
            f"{kind} {number}": (kind, stretch)
            for kind, own in self._custom.items()
            for number, stretch in enumerate(own)
        }
        custom = [
            CustomActivity(id, s.name, s.first_due, s.interval, s.last_due)
            for id, (_, s) in stretches.items()
        ]
        found: list[tuple[str, str, calendar.CalendarActivity]] = []
        for activity in self._compute(custom):
            if activity.kind in stretches:
                kind, stretch = stretches[activity.kind]
                if activity.due_date >= stretch.valid_from:
                    found.append((kind, stretch.name, activity))
            elif _period_end(activity.period) >= self._first:
                found.append((activity.kind, ActivityKind(activity.kind).label, activity))
        return found

    def _compute(self, custom: Sequence[CustomActivity]) -> list[calendar.CalendarActivity]:
        years = self._years[0]
        profile = self._profile

        def known[T, S](
            facts: Sequence[Dated[T]], read: Callable[[T], S]
        ) -> tuple[calendar.Dated[S], ...]:
            """What applied on the first day is also used for the days before it, in a
            period that began earlier. Periods that ended before it are left out."""
            return tuple(
                calendar.Dated(
                    min(years[0].start, self._first)
                    if fact.valid_from == self._first
                    else fact.valid_from,
                    read(fact.value),
                )
                for fact in facts
            )

        obligations = ObligationProfile(
            company_form=profile.company_form,
            financial_years=tuple(years),
            vat_periods=known(profile.vat_period, calendar.VatPeriod),
            is_employer=known(profile.is_employer, bool),
            has_preliminary_tax=known(profile.has_preliminary_tax, bool),
            eu_trade=known(profile.eu_trade, bool),
            large_taxpayer=known(profile.large_taxpayer, bool),
        )
        try:
            months = [Month(int(name[:4]), int(name[5:])) for name in self._reconciliations]
            return calendar.activities(
                obligations, custom, self._rules(), self._first, self._last, months
            )
        except CalendarError as err:
            fact = _FACTS[err.field]
            raise _incomplete({fact: str(err).removeprefix(f"{err.field}: ")}) from None

    # --- The reconciliation ---

    @cached_property
    def _reconciliations(self) -> dict[str, Reconciliations]:
        """Every month with something to reconcile."""
        years = self._years[0]
        store = ReconciliationStore(self._conn, years)
        accounts = store.accounts()
        if not accounts:
            return {}
        found: dict[str, Reconciliations] = {}
        # Before the first financial year there is no business to reconcile.
        first = max(min(account.valid_from for account in accounts), years[0].start)
        last = min(self._last, years[-1].end)
        for month in (Month(m // 12, m % 12 + 1) for m in range(_index(first), _index(last) + 1)):
            try:
                due = store.due(month)
            except ProfileError as err:
                raise _incomplete({Fact.ACCOUNTING_METHOD: str(err)}) from None
            if not due:
                continue
            if month > Month(self.today.year, self.today.month):
                # Nothing can have been read in yet.
                found[str(month)] = Reconciliations(
                    tuple((account, Reconciled.MISSING) for account in due), None
                )
                continue
            now = [store.reconciliation(account.id, month) for account in due]
            approvals = [r.approval for r in now if r.approval and r.status == Reconciled.APPROVED]
            approved = None
            if len(approvals) == len(now):
                latest = max(approvals, key=lambda approval: approval.at)
                approved = Mark(True, latest.by, latest.at)
            found[str(month)] = Reconciliations(tuple((r.account, r.status) for r in now), approved)
        return found

    def _not_reconciled(self, period: str) -> tuple[str, ...]:
        this_month = Month(self.today.year, self.today.month)
        return tuple(
            str(month)
            for month in _months_of(period)
            if month < this_month
            and (found := self._reconciliations.get(str(month)))
            and not found.approved
        )

    def _rules(self) -> RulePackage:
        """Those of the year that runs, or of the first year after it that there are any for.

        A business that has ceased has only its last year.
        """
        years = self._years[0]
        for year in years:
            if year.end >= self.today:
                with suppress(RuleError):
                    return package_for(year)
        return package_for(years[-1])

    # --- What people have added ---

    def _code(self, kind: str, period: str) -> str:
        """Six characters that are the same every time, and differ between companies."""
        source = f"{self._tenant} {kind} {period}".encode()
        return base64.b32encode(hashlib.sha256(source).digest()).decode()[:6]

    @cached_property
    def _tenant(self) -> str:
        return self._conn.execute(text("SELECT current_setting('app.tenant_id')")).scalar_one()

    def _marks(self) -> dict[tuple[str, str], Mark]:
        found = {_key(row): row for row in self._select("SELECT * FROM calendar_marks")}
        return {key: Mark(True, row["by"], row["at"]) for key, row in found.items() if row["done"]}

    def _own_days(self) -> dict[tuple[str, str], OwnDay]:
        found = {_key(row): row for row in self._select("SELECT * FROM calendar_own_days")}
        return {key: OwnDay(row["day"], row["reason"]) for key, row in found.items() if row["day"]}

    def _links(self) -> dict[tuple[str, str], list[LinkedCase]]:
        rows = self._select("SELECT * FROM calendar_cases")
        linked = {(*_key(row), row["case_number"]): row["linked"] for row in rows}
        bank = CaseBank(self._conn)
        found: dict[tuple[str, str], list[LinkedCase]] = defaultdict(list)
        for kind, period, number in sorted(key for key, is_linked in linked.items() if is_linked):
            if case := bank.get(number):
                found[kind, period].append(LinkedCase(number, case.title, case.status))
        return found

    def _select(self, query: str, **params: object) -> list[RowMapping]:
        """Rows in the order they were added."""
        return list(query_all(self._conn, text(f"{query} ORDER BY position"), **params))

    def _add(self, table: str, by: str, **values: object) -> None:
        values |= {"by": by, "at": self._now}
        names = ", ".join(values)
        marks = ", ".join(f":{name}" for name in values)
        self._conn.execute(text(f"INSERT INTO {table} ({names}) VALUES ({marks})"), values)

    def _lock(self) -> None:
        """One change at a time in each company, so that none is built on an old calendar."""
        self._conn.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "hashtextextended('calendar ' || current_setting('app.tenant_id'), 0))"
            )
        )


# What the core calls the facts.
_FACTS = {
    "financial_years": Fact.YEAR_END_MONTH,
    "vat_periods": Fact.VAT_PERIOD,
    "is_employer": Fact.IS_EMPLOYER,
    "has_preliminary_tax": Fact.HAS_PRELIMINARY_TAX,
    "eu_trade": Fact.EU_TRADE,
    "large_taxpayer": Fact.LARGE_TAXPAYER,
}


def _index(day: date) -> int:
    return day.year * 12 + day.month - 1


def _key(row: RowMapping) -> tuple[str, str]:
    return row["kind"], row["period"]


# --- What Claude sends ---

Text = Annotated[str, Field(pattern=r"\S", max_length=500)]
Codes = Annotated[
    list[str],
    Field(min_length=1, max_length=500, description="Koden för varje rad, ur listan som visades."),
]
Activity = Annotated[Text, Field(description="Aktivitetens namn, som i kalendern.")]
Period = Annotated[Text, Field(description="Perioden, som i kalendern, t.ex. 2027-Q1.")]
Reason = Annotated[Text, Field(description="Varför, t.ex. beviljat anstånd.")]
CaseNumber = Annotated[int, Field(ge=1, le=2**31 - 1, description="Ärendets nummer.")]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ViewQuery(_Input):
    start: date | None = Field(None, alias="fran")
    end: date | None = Field(None, alias="till")


class MarkBody(_Input):
    codes: Codes = Field(alias="rader")
    done: bool = Field(alias="klar")


class NewActivityBody(_Input):
    name: Text = Field(alias="namn")
    first_due: date = Field(alias="forsta_datum")
    interval: IntervalName = Field(alias="intervall")
    last_due: date | None = Field(None, alias="sista_datum")


class EditActivityBody(_Input):
    activity: Activity = Field(alias="aktivitet")
    start: date = Field(alias="fran")
    name: Text | None = Field(None, alias="namn")
    interval: IntervalName | None = Field(None, alias="intervall")
    next_due: date | None = Field(None, alias="nasta_datum")


class EndActivityBody(_Input):
    activity: Activity = Field(alias="aktivitet")
    start: date = Field(alias="fran")


class OwnDayBody(_Input):
    activity: Activity = Field(alias="aktivitet")
    period: Period
    day: date | None = Field(None, alias="dag")
    reason: Reason = Field(alias="anledning")


class LinkBody(_Input):
    activity: Activity = Field(alias="aktivitet")
    period: Period
    case: CaseNumber = Field(alias="arende")
    remove: bool = Field(False, alias="ta_bort")


# --- Endpoints ---

router = tenant_router("/api/kalender")


def now() -> datetime:
    return datetime.now(UTC)


def company_calendar(
    conn: Annotated[Connection, Depends(tenant_connection)],
    at: Annotated[datetime, Depends(now)],
) -> CompanyCalendar:
    return CompanyCalendar(conn, at)


Calendar = Annotated[CompanyCalendar, Depends(company_calendar)]
CurrentMember = Annotated[Member, Depends(current_member)]


@router.get("")
def show_calendar(query: Annotated[ViewQuery, Query()], company: Calendar) -> dict[str, Any]:
    view = company.view(query.start, query.end)
    return {
        "idag": view.today,
        "raknat_fran": view.computed_from,
        "rader": [{"nummer": n} | _shown_here(row) for n, row in enumerate(view.rows, 1)],
        "beraknade_rakenskapsar": [f"{year.start}–{year.end}" for year in view.computed_years],
    }


@router.post("/klarmarkeringar")
def mark_rows(body: MarkBody, company: Calendar, member: CurrentMember) -> dict[str, Any]:
    changed, unchanged = company.mark(body.codes, body.done, member.subject)
    return {
        "andrade": [_shown_here(row) for row in changed],
        "oforandrade": [_shown_here(row) for row in unchanged],
    }


@router.post("/aktiviteter")
def add_activity(body: NewActivityBody, company: Calendar, member: CurrentMember) -> dict[str, Any]:
    return _shown_activity(
        *company.add_activity(
            body.name, body.first_due, body.interval.interval, body.last_due, member.subject
        )
    )


@router.post("/aktiviteter/andringar")
def edit_activity(
    body: EditActivityBody, company: Calendar, member: CurrentMember
) -> dict[str, Any]:
    interval = body.interval.interval if body.interval else None
    return _shown_activity(
        *company.edit_activity(
            body.activity, body.start, body.name, interval, body.next_due, member.subject
        )
    )


@router.post("/aktiviteter/avslut")
def end_activity(body: EndActivityBody, company: Calendar, member: CurrentMember) -> dict[str, Any]:
    return _shown_activity(*company.end_activity(body.activity, body.start, member.subject))


@router.post("/egna-dagar")
def set_own_day(body: OwnDayBody, company: Calendar, member: CurrentMember) -> dict[str, Any]:
    return shown_row(
        company.set_own_day(body.activity, body.period, body.day, body.reason, member.subject)
    )


@router.post("/arenden")
def link_case(body: LinkBody, company: Calendar, member: CurrentMember) -> dict[str, Any]:
    return shown_row(
        company.link_case(body.activity, body.period, body.case, not body.remove, member.subject)
    )


def shown_row(row: Row) -> dict[str, Any]:
    """A row as Claude sees it, with only what there is to say.

    It is also shown among all companies, so it has no accounts and no balances.
    """
    shown: dict[str, Any] = {
        "kod": row.code,
        "aktivitet": row.name,
        "period": row.period,
        "sista_dag": row.day,
        "status": row.status,
        "regel": row.rule_id,
    }
    if row.own_day:
        shown |= {"ordinarie_dag": row.ordinary_day, "anledning": row.own_day.reason}
    if row.mark:
        shown["klar"] = {"vem": row.mark.by, "nar": row.mark.at.isoformat(timespec="seconds")}
    if row.cases:
        shown["arenden"] = [
            {"nummer": case.number, "titel": case.title, "status": case.status.label}
            for case in row.cases
        ]
    if row.reconciliations:
        shown["avstamningar"] = str(row.reconciliations)
    if row.not_reconciled:
        shown["ej_avstamda"] = list(row.not_reconciled)
    return shown


def _shown_here(row: Row) -> dict[str, Any]:
    """A row in the calendar of the company itself."""
    shown = shown_row(row)
    if row.reconciliations and row.reconciliations.remaining:
        shown["aterstar"] = [
            {
                "namn": account.name,
                "konton": [str(number.value) for number in account.accounts],
                "status": status.label,
            }
            for account, status in row.reconciliations.remaining
        ]
    return shown


def _shown_activity(name: str, coming: list[date]) -> dict[str, Any]:
    return {"aktivitet": name, "kommande": coming}


# --- Tools ---


def register(server: MCPServer) -> None:
    """Add the tools of the calendar."""
    server.add_tool(show_calendar_tool, name="visa_kalender", annotations=READS)
    server.add_tool(mark_rows_tool, name="klarmarkera", annotations=WRITES)
    server.add_tool(add_activity_tool, name="lagg_till_aktivitet", annotations=WRITES)
    server.add_tool(edit_activity_tool, name="andra_aktivitet", annotations=WRITES)
    server.add_tool(end_activity_tool, name="avsluta_aktivitet", annotations=WRITES)
    server.add_tool(set_own_day_tool, name="satt_egen_dag", annotations=WRITES)
    server.add_tool(link_case_tool, name="koppla_arende", annotations=WRITES)


async def _post(ctx: Context, path: str, body: BaseModel, call_id: str) -> dict[str, Any]:
    json = body.model_dump(mode="json", by_alias=True, exclude_none=True)
    return await call_api(ctx, "POST", f"/kalender{path}", json=json, call_id=call_id)


async def show_calendar_tool(
    ctx: Context, fran: date | None = None, till: date | None = None
) -> dict[str, Any]:
    """Bolagets återkommande aktiviteter: moms, skatter, bokslut och egna, med sista dag.

    Utan datum: 90 dagar framåt, allt försenat och det som klarmarkerats de senaste 30
    dagarna. Med bara till räcker listan dit i stället. Med fran visas bara de dagarna.

    Visa svaret som en tabell och inget mer, i samma ordning och med samma nummer:
    | Nr | Aktivitet | Period | Sista dag | Status |
    Visa aldrig kod, men behåll den: klarmarkera behöver den. Finns ordinarie_dag är
    sista_dag en egen dag: skriv den ordinarie dagen inom parentes. Nämn kopplade ärenden.
    Skriv avstamningar, t.ex. "2 av 3 klara", efter status. Månader i ej_avstamda är inte
    avstämda: säg det, men det hindrar inte momsen. visa_avstamning visar vad som återstår.
    Säg till om beraknade_rakenskapsar inte är tom: de åren finns inte i Fortnox. Perioder
    som slutade före raknat_fran visas inte.
    """
    dates = {"fran": fran, "till": till}
    params = {name: day.isoformat() for name, day in dates.items() if day}
    return await call_api(ctx, "GET", "/kalender", params={**params})


async def mark_rows_tool(
    ctx: Context, rader: Codes, klar: bool, anrop_id: CallId
) -> dict[str, Any]:
    """Markera rader i kalendern som klara, eller ångra det med klar = false.

    Användaren skriver till exempel "1,2,3 klar" eller "ångra 2". Numren gäller listan
    som visades senast: skicka kod för de raderna. Har ingen lista visats: visa den och
    fråga. "Ångra" utan nummer gäller raderna som ändrades senast.
    Räkna upp aktivitet och period för raderna i andrade, och säg vilka i oforandrade som
    redan var så. Säg vad som står i aterstar: en avstämning kan klarmarkeras ändå, men blir
    klar av sig själv när allt är godkänt. Har en rad ärenden som inte är klara: säg det.
    Det här bokför inget och lämnar ingen deklaration.
    """
    return await _post(ctx, "/klarmarkeringar", MarkBody(rader=rader, klar=klar), anrop_id)


async def add_activity_tool(
    ctx: Context,
    namn: Text,
    forsta_datum: date,
    intervall: IntervalName,
    anrop_id: CallId,
    sista_datum: date | None = None,
) -> dict[str, Any]:
    """Lägg till en egen återkommande aktivitet i bolagets kalender.

    Moms, skatter och bokslut finns redan och följer lagen. Den 31 i månaden blir sista
    dagen i kortare månader. Visa dagarna i kommande för användaren.
    """
    body = NewActivityBody(
        namn=namn, forsta_datum=forsta_datum, intervall=intervall, sista_datum=sista_datum
    )
    return await _post(ctx, "/aktiviteter", body, anrop_id)


async def edit_activity_tool(
    ctx: Context,
    aktivitet: Activity,
    fran: date,
    anrop_id: CallId,
    namn: Text | None = None,
    intervall: IntervalName | None = None,
    nasta_datum: date | None = None,
) -> dict[str, Any]:
    """Ändra en egen aktivitet från ett datum. Det som var tidigare ligger kvar.

    Ett nytt intervall behöver nasta_datum. En avslutad aktivitet börjar igen med
    nasta_datum. Med nasta_datum ersätts ändringar som var planerade till senare. Visa
    dagarna i kommande för användaren.
    """
    body = EditActivityBody(
        aktivitet=aktivitet, fran=fran, namn=namn, intervall=intervall, nasta_datum=nasta_datum
    )
    return await _post(ctx, "/aktiviteter/andringar", body, anrop_id)


async def end_activity_tool(
    ctx: Context, aktivitet: Activity, fran: date, anrop_id: CallId
) -> dict[str, Any]:
    """Avsluta en egen aktivitet: inga nya tillfällen från datumet. Tidigare ligger kvar.

    En lagstyrd aktivitet kan inte avslutas. Den följer bolagets uppgifter, som ändras med
    foresla_bolagsuppgifter.
    """
    return await _post(
        ctx, "/aktiviteter/avslut", EndActivityBody(aktivitet=aktivitet, fran=fran), anrop_id
    )


async def set_own_day_tool(
    ctx: Context,
    aktivitet: Activity,
    period: Period,
    anledning: Reason,
    anrop_id: CallId,
    dag: date | None = None,
) -> dict[str, Any]:
    """Sätt en egen dag för en aktivitet i en enda period, t.ex. ett beviljat anstånd.

    Lagens dag visas bredvid. Utan dag tas den egna dagen bort och lagens dag gäller igen.
    """
    body = OwnDayBody(aktivitet=aktivitet, period=period, dag=dag, anledning=anledning)
    return await _post(ctx, "/egna-dagar", body, anrop_id)


async def link_case_tool(
    ctx: Context,
    aktivitet: Activity,
    period: Period,
    arende: CaseNumber,
    anrop_id: CallId,
    ta_bort: bool = False,
) -> dict[str, Any]:
    """Koppla ett ärende till en aktivitet i en period, eller ta bort kopplingen.

    Ärendet ändras inte. Det hindrar inte att aktiviteten klarmarkeras.
    """
    body = LinkBody(aktivitet=aktivitet, period=period, arende=arende, ta_bort=ta_bort)
    return await _post(ctx, "/arenden", body, anrop_id)
