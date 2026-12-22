"""Acceptance and property tests for periods, bound to specs/karna/perioder.feature."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.correction import CorrectionDetails, CorrectionVoucher, reverse
from my_accountant.ledger.journal import Journal, JournalEntry
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import (
    AccountingPeriods,
    FinancialYear,
    Period,
    PeriodError,
    YearDeviation,
)
from my_accountant.ledger.voucher import Voucher, VoucherRow

scenarios("karna/perioder.feature")

ZERO = Money(0)
AMOUNT = Money(50000)
JANUARY, FEBRUARY, MARCH = (Period(2026, month) for month in (1, 2, 3))


def calendar_year(year: int) -> FinancialYear:
    return FinancialYear(date(year, 1, 1), date(year, 12, 31), CompanyForm.AB)


def voucher_on(booking_date: date, event_date: date = date(2026, 3, 14)) -> Voucher:
    return Voucher(
        event_date=event_date,
        booking_date=booking_date,
        description="Kontorsmaterial",
        counterparty="Pappershandeln AB",
        source_document_ids=("U-1",),
        rows=(
            VoucherRow(AccountNumber(6110), AMOUNT, ZERO),
            VoucherRow(AccountNumber(1930), ZERO, AMOUNT),
        ),
    )


def locked_through_march() -> AccountingPeriods:
    periods = AccountingPeriods([calendar_year(2026)])
    for period in (JANUARY, FEBRUARY, MARCH):
        periods.lock(period)
    return periods


# --- Scenarios ---


@dataclass
class Ctx:
    years: list[FinancialYear] = field(default_factory=lambda: [])
    periods: AccountingPeriods = field(default_factory=lambda: AccountingPeriods([]))
    journal: Journal = field(default_factory=Journal)
    original: JournalEntry | None = None
    correction: CorrectionVoucher | None = None
    error: PeriodError | None = None
    refused: ValueError | None = None
    outcome: str = ""


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given(parsers.parse("räkenskapsåret {year:d} utan låsta perioder"))
def _(ctx: Ctx, year: int) -> None:
    ctx.years = [calendar_year(year)]
    ctx.periods = AccountingPeriods(ctx.years)


@given(parsers.parse("räkenskapsåren {first:d} och {second:d} utan låsta perioder"))
def _(ctx: Ctx, first: int, second: int) -> None:
    ctx.years = [calendar_year(first), calendar_year(second)]
    ctx.periods = AccountingPeriods(ctx.years)


@given("räkenskapsåret 2026 med januari till mars låsta")
def _(ctx: Ctx) -> None:
    ctx.periods = locked_through_march()


@given(
    parsers.parse(
        'räkenskapsåret 2026 med januari till mars låsta och verifikationen "{entry_id}" i mars'
    )
)
def _(ctx: Ctx, entry_id: str) -> None:
    ctx.periods = locked_through_march()
    ctx.original = ctx.journal.append(voucher_on(date(2026, 3, 14)))
    assert ctx.original.id == entry_id


@when(parsers.parse('en verifikation med bokföringsdag "{day}" kontrolleras'))
def _(ctx: Ctx, day: str) -> None:
    ctx.error = ctx.periods.check(voucher_on(date.fromisoformat(day)))


@when(parsers.parse('"{entry_id}" rättas med bokföringsdag "{day}"'))
def _(ctx: Ctx, entry_id: str, day: str) -> None:
    assert ctx.original is not None and ctx.original.id == entry_id
    booking_date = date.fromisoformat(day)
    details = CorrectionDetails("fel konto", "Emil", booking_date, booking_date)
    ctx.correction = reverse(ctx.original, details)
    ctx.error = ctx.periods.check(ctx.correction)


@when("någon försöker låsa upp mars")
def _() -> None:
    pass  # There is nothing to call: the next step pins the public interface.


@when("mars låses")
def _(ctx: Ctx) -> None:
    with pytest.raises(ValueError) as caught:
        ctx.periods.lock(MARCH)
    ctx.refused = caught.value


@when("januari 2026 låses")
def _(ctx: Ctx) -> None:
    ctx.periods.lock(JANUARY)


@when(
    parsers.parse(
        'ett räkenskapsår för "{form}" skapas från "{start}" till "{end}" '
        'med avvikelsen "{deviation}"'
    )
)
def _(ctx: Ctx, form: str, start: str, end: str, deviation: str) -> None:
    kind = None if deviation == "ingen" else YearDeviation(deviation)
    try:
        FinancialYear(date.fromisoformat(start), date.fromisoformat(end), CompanyForm(form), kind)
    except ValueError:
        ctx.outcome = "ogiltigt"
    else:
        ctx.outcome = "giltigt"


@then(parsers.parse('underkänns den med felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.error is not None
    assert ctx.error.code == code
    assert ctx.error.message


@then(parsers.parse('är närmaste öppna dag "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    assert ctx.error is not None
    assert ctx.error.next_open_day == date.fromisoformat(day)


@then(parsers.parse('godkänns rättelsen i april och pekar på "{entry_id}"'))
def _(ctx: Ctx, entry_id: str) -> None:
    assert ctx.error is None
    assert ctx.correction is not None
    assert ctx.correction.booking_date.month == 4
    assert ctx.correction.corrects == entry_id


@then("finns det inget sätt att göra det")
def _(ctx: Ctx) -> None:
    public = {name for name in dir(ctx.periods) if not name.startswith("_")}
    assert public == {"check", "is_locked", "lock", "lock_year"}
    assert ctx.periods.is_locked(MARCH)


@then("avvisas låsningen och alla perioder är öppna")
def _(ctx: Ctx) -> None:
    assert ctx.refused is not None
    assert not any(ctx.periods.is_locked(p) for year in ctx.years for p in year.periods())


@then("är januari 2026 låst och december 2025 öppen")
def _(ctx: Ctx) -> None:
    assert ctx.periods.is_locked(JANUARY)
    assert not ctx.periods.is_locked(Period(2025, 12))


@then(parsers.parse('är resultatet "{outcome}"'))
def _(ctx: Ctx, outcome: str) -> None:
    assert ctx.outcome == outcome


# --- Invariants ---


@st.composite
def first_years(draw: st.DrawFn) -> FinancialYear:
    """A valid first year: any start day, ending with a month up to 18 months later."""
    start = draw(st.dates(date(2000, 1, 1), date(2050, 12, 31)))
    months = draw(st.integers(min_value=1, max_value=17))
    index = start.year * 12 + start.month - 1 + months
    end = date(index // 12, index % 12 + 1, 1) - timedelta(days=1)
    return FinancialYear(start, end, CompanyForm.AB, YearDeviation.STARTED)


@for_all(first_years())
def test_every_day_in_a_year_belongs_to_exactly_one_period(year: FinancialYear) -> None:
    days = [year.start + timedelta(days=n) for n in range((year.end - year.start).days + 1)]
    periods = list(year.periods())
    assert periods == sorted(set(periods))
    assert {Period(day.year, day.month) for day in days} == set(periods)


@for_all(
    st.integers(min_value=0, max_value=12),
    st.integers(min_value=0, max_value=12),
    st.dates(date(2024, 12, 1), date(2027, 1, 31)),
)
def test_a_voucher_is_accepted_only_in_an_open_period(
    locked_2025: int, locked_2026: int, day: date
) -> None:
    periods = AccountingPeriods([calendar_year(2025), calendar_year(2026)])
    locked = {2025: locked_2025, 2026: locked_2026}
    for year, count in locked.items():
        for month in range(1, count + 1):
            periods.lock(Period(year, month))

    def is_open(candidate: date) -> bool:
        return candidate.year in locked and candidate.month > locked[candidate.year]

    error = periods.check(voucher_on(day))
    assert (error is None) == is_open(day)
    if error is not None:
        later = (day + timedelta(days=n) for n in range(1, 800))
        assert error.next_open_day == next((d for d in later if is_open(d)), None)
        expected = "PERIOD_LOCKED" if day.year in locked else "OUTSIDE_FINANCIAL_YEAR"
        assert error.code == expected


# --- Rules from the spec without a scenario ---


def test_the_booking_date_decides_and_not_the_event_date() -> None:
    voucher = voucher_on(date(2026, 4, 1), event_date=date(2026, 3, 14))
    assert locked_through_march().check(voucher) is None


def test_locking_a_year_locks_every_period_in_it_and_no_other() -> None:
    years = [calendar_year(2025), calendar_year(2026)]
    periods = AccountingPeriods(years)
    periods.lock(Period(2025, 1))
    periods.lock_year(years[0])
    assert all(periods.is_locked(period) for period in years[0].periods())
    assert not any(periods.is_locked(period) for period in years[1].periods())


def test_a_period_or_year_outside_the_books_cannot_be_locked() -> None:
    periods = AccountingPeriods([calendar_year(2026)])
    with pytest.raises(ValueError):
        periods.lock(Period(2027, 1))
    with pytest.raises(ValueError):
        periods.lock_year(calendar_year(2027))


def test_a_first_year_can_start_in_the_middle_of_a_month() -> None:
    year = FinancialYear(
        date(2026, 3, 17), date(2026, 12, 31), CompanyForm.EF, YearDeviation.STARTED
    )
    assert next(iter(year.periods())) == MARCH
    error = AccountingPeriods([year]).check(voucher_on(date(2026, 3, 16)))
    assert error is not None
    assert error.code == "OUTSIDE_FINANCIAL_YEAR"
    assert error.next_open_day == date(2026, 3, 17)


@pytest.mark.parametrize("second", [2025, 2027, 2024])
def test_years_must_follow_each_other(second: int) -> None:
    with pytest.raises(ValueError):
        AccountingPeriods([calendar_year(2025), calendar_year(second)])


def test_a_year_cannot_follow_one_where_the_obligation_ceased() -> None:
    ceased = FinancialYear(
        date(2026, 1, 1), date(2026, 8, 15), CompanyForm.AB, YearDeviation.CEASED
    )
    restarted = FinancialYear(
        date(2026, 8, 16), date(2026, 12, 31), CompanyForm.AB, YearDeviation.STARTED
    )
    with pytest.raises(ValueError):
        AccountingPeriods([ceased, restarted])


@pytest.mark.parametrize(
    ("form", "start", "end", "deviation"),
    [
        # Only a first year may start inside a month, and only a last one may end there.
        ("AB", date(2026, 3, 17), date(2026, 12, 31), YearDeviation.CHANGED),
        ("AB", date(2026, 3, 1), date(2026, 12, 30), YearDeviation.CHANGED),
        ("AB", date(2026, 3, 17), date(2027, 3, 16), None),
        # A changed year is at most eighteen months, and a last one shorter than twelve.
        ("AB", date(2026, 1, 1), date(2027, 7, 31), YearDeviation.CHANGED),
        ("AB", date(2026, 1, 1), date(2026, 12, 31), YearDeviation.CEASED),
        # A sole trader's year ends with the calendar year unless the obligation ceases.
        ("EF", date(2026, 3, 17), date(2027, 2, 28), YearDeviation.STARTED),
        ("EF", date(2026, 3, 1), date(2026, 8, 15), YearDeviation.CEASED),
        ("AB", date(2026, 12, 31), date(2026, 1, 1), YearDeviation.STARTED),
    ],
)
def test_invalid_years_cannot_be_created(
    form: str, start: date, end: date, deviation: YearDeviation | None
) -> None:
    with pytest.raises(ValueError):
        FinancialYear(start, end, CompanyForm(form), deviation)


def test_a_changed_year_for_a_sole_trader_ends_with_the_calendar_year() -> None:
    year = FinancialYear(
        date(2026, 5, 1), date(2026, 12, 31), CompanyForm.EF, YearDeviation.CHANGED
    )
    assert len(list(year.periods())) == 8


@pytest.mark.parametrize("month", [0, 13])
def test_a_period_is_a_real_month(month: int) -> None:
    with pytest.raises(ValueError):
        Period(2026, month)
