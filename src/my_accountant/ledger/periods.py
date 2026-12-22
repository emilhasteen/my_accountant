"""Financial years, periods and locking. A locked period can never be unlocked."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from itertools import pairwise

from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.voucher import Voucher

_DAY = timedelta(days=1)


class YearDeviation(StrEnum):
    """Why a financial year is not twelve months (BFL 3 kap. 3 §)."""

    STARTED = "STARTED"
    CHANGED = "CHANGED"
    CEASED = "CEASED"


class PeriodErrorCode(StrEnum):
    PERIOD_LOCKED = "PERIOD_LOCKED"
    OUTSIDE_FINANCIAL_YEAR = "OUTSIDE_FINANCIAL_YEAR"


@dataclass(frozen=True, slots=True)
class PeriodError:
    """Why a voucher cannot be booked on its date. ``message`` is in Swedish."""

    code: PeriodErrorCode
    message: str
    next_open_day: date | None


@dataclass(frozen=True, slots=True, order=True)
class Period:
    """One calendar month."""

    year: int
    month: int

    def __post_init__(self) -> None:
        date(self.year, self.month, 1)  # raises ValueError if there is no such month

    def __str__(self) -> str:
        return f"{self.year}-{self.month:02}"


@dataclass(frozen=True, slots=True)
class FinancialYear:
    start: date
    end: date
    company_form: CompanyForm
    deviation: YearDeviation | None = None

    def __post_init__(self) -> None:
        problem = _length_problem(self) or _boundary_problem(self)
        if problem:
            raise ValueError(f"räkenskapsåret {self.start}–{self.end}: {problem}")

    def periods(self) -> tuple[Period, ...]:
        """The months of the year in order. The first and last may be partial."""
        first, last = _month_index(self.start), _month_index(self.end)
        return tuple(Period(i // 12, i % 12 + 1) for i in range(first, last + 1))


class AccountingPeriods:
    """The consecutive financial years of one business, and what is locked in them."""

    def __init__(self, years: Sequence[FinancialYear]) -> None:
        for earlier, later in pairwise(years):
            if later.start != earlier.end + _DAY:
                raise ValueError(f"räkenskapsåret {later.start} följer inte på {earlier.end}")
            if earlier.deviation == YearDeviation.CEASED:
                raise ValueError(f"bokföringsskyldigheten upphörde {earlier.end}")
        self._years = tuple(years)
        self._locked: set[Period] = set()

    def lock(self, period: Period) -> None:
        """Lock a period. Every earlier period in its financial year must be locked."""
        for earlier in self._year_of(period).periods():
            if earlier < period and earlier not in self._locked:
                raise ValueError(f"{earlier} måste låsas före {period}")
        self._locked.add(period)

    def lock_year(self, year: FinancialYear) -> None:
        if year not in self._years:
            raise ValueError(f"räkenskapsåret {year.start}–{year.end} finns inte")
        self._locked.update(year.periods())

    def is_locked(self, period: Period) -> bool:
        self._year_of(period)
        return period in self._locked

    def check(self, voucher: Voucher) -> PeriodError | None:
        """Say why the voucher cannot be booked, or None if its booking date is open."""
        day = voucher.booking_date
        if not any(year.start <= day <= year.end for year in self._years):
            code = PeriodErrorCode.OUTSIDE_FINANCIAL_YEAR
            message = f"{day} ligger utanför bolagets räkenskapsår"
        elif (period := Period(day.year, day.month)) in self._locked:
            code = PeriodErrorCode.PERIOD_LOCKED
            message = f"perioden {period} är låst"
        else:
            return None
        return PeriodError(code, message, next(self._open_days_after(day), None))

    def _open_days_after(self, day: date) -> Iterator[date]:
        """The first day of every open period that starts after the given day."""
        for year in self._years:
            for period in year.periods():
                first = max(year.start, date(period.year, period.month, 1))
                if first > day and period not in self._locked:
                    yield first

    def _year_of(self, period: Period) -> FinancialYear:
        for year in self._years:
            if period in year.periods():
                return year
        raise ValueError(f"{period} ligger utanför bolagets räkenskapsår")


def _length_problem(year: FinancialYear) -> str | None:
    """BFL 3 kap. 1 and 3 §§."""
    if year.end < year.start:
        return "slutar innan det börjar"
    twelve_months = _add_months(year.start, 12) - _DAY
    match year.deviation:
        case None if year.end != twelve_months:
            return "ska vara tolv kalendermånader"
        case YearDeviation.CEASED if year.end >= twelve_months:
            return "ska vara kortare än tolv månader"
        case YearDeviation.STARTED | YearDeviation.CHANGED if year.end >= _add_months(
            year.start, 18
        ):
            return "får vara högst arton månader"
        case _:
            return None


def _boundary_problem(year: FinancialYear) -> str | None:
    started = year.deviation == YearDeviation.STARTED
    ceased = year.deviation == YearDeviation.CEASED
    if year.start.day != 1 and not started:
        return "ska börja den första i en månad"
    if (year.end + _DAY).day != 1 and not ceased:
        return "ska sluta den sista i en månad"
    if year.company_form == CompanyForm.EF:
        # BFL 3 kap. 1 §: a natural person has the calendar year as financial year.
        if year.start.month != 1 and year.deviation in (None, YearDeviation.CEASED):
            return "ska börja den 1 januari för en enskild firma"
        if year.end.month != 12 and not ceased:
            return "ska sluta den 31 december för en enskild firma"
    return None


def _month_index(day: date) -> int:
    return day.year * 12 + day.month - 1


def _add_months(day: date, months: int) -> date:
    """The same day of a later month, or its last day if the month is shorter."""
    index = _month_index(day) + months
    first = date(index // 12, index % 12 + 1, 1)
    last = date((index + 1) // 12, (index + 1) % 12 + 1, 1) - _DAY
    return min(first + timedelta(days=day.day - 1), last)
