"""Acceptance and property tests for reconciling against the copy of Fortnox, bound to
specs/minne/avstamning-ur-kopian.feature.

Interface under test, in ``memory.reconciliations``:

* ``ReconciliationStore`` reads the ledger's side from ``LedgerCopy`` by itself.
* ``AccountReconciliation.book_source`` is a ``BookSource`` with ``fetched_at`` and
  ``opening`` (``OpeningSource``), or None when no day of the period comes from the copy.
* A row from the copy has the number of the voucher first in its text.
* ``add_book_statement`` refuses with ``RefusalCode.ALREADY_FETCHED`` when it adds nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from conftest import Database
from hypothesis import given as for_all
from hypothesis import settings
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.db.copy import FetchedVoucher, LedgerCopy, Snapshot, YearContents
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.session import tenant_session
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.calendar import Interval
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, Period
from my_accountant.ledger.reconciliation import AccountKind, BankReconciliation, Row, Statement
from my_accountant.ledger.voucher import VoucherRow
from my_accountant.memory.reconciliations import (
    AccountReconciliation,
    BookSource,
    Missing,
    OpeningSource,
    ReconciliationRefused,
    ReconciliationStore,
    RefusalCode,
    Source,
    Status,
)

scenarios("minne/avstamning-ur-kopian.feature")

ZERO = Money(0)
BANK, OTHER = AccountNumber(1930), AccountNumber(3001)
START, END = date(2027, 1, 1), date(2027, 1, 31)
JANUARY, FEBRUARY = Period(2027, 1), Period(2027, 2)


def calendar_year(year: int) -> FinancialYear:
    return FinancialYear(date(year, 1, 1), date(year, 12, 31), CompanyForm.AB)


Y2025, Y2026, Y2027 = calendar_year(2025), calendar_year(2026), calendar_year(2027)


def kr(amount: str) -> Money:
    return Money.parse(amount)


def noon(iso: str) -> datetime:
    return datetime.fromisoformat(f"{iso}T12:00:00").replace(tzinfo=UTC)


def voucher(number: str, day: date, amount: Money, text: str = "") -> FetchedVoucher:
    debit, credit = (amount, ZERO) if amount > ZERO else (ZERO, -amount)
    return FetchedVoucher(
        calendar_year(day.year),
        VoucherNumber.parse(number),
        day,
        text,
        (VoucherRow(BANK, debit, credit), VoucherRow(OTHER, credit, debit)),
    )


def bank_statement(
    closing: str, *rows: Row, opening: str = "1 000,00", start: date = START, end: date = END
) -> Statement:
    return Statement(start, end, kr(opening), kr(closing), rows)


@dataclass
class Ctx:
    db: Database
    tenant: UUID
    account: str = ""
    fetched_at: str = "2027-02-05"
    opening: dict[FinancialYear, str | None] = field(default_factory=lambda: {Y2027: "1 000,00"})
    vouchers: list[FetchedVoucher] = field(default_factory=lambda: [])
    seen: AccountReconciliation | None = None
    code: RefusalCode | None = None

    def fetch(self) -> None:
        """Save what is in ``opening`` and ``vouchers`` as everything there is in Fortnox."""
        save(self.db, self.tenant, self.opening, self.vouchers, noon(self.fetched_at))

    def use[T](self, action: Callable[[ReconciliationStore], T]) -> T:
        with tenant_session(self.db.app, self.tenant) as conn:
            return action(ReconciliationStore(conn, [Y2026, Y2027]))

    def bank(self, statement: Statement) -> None:
        self.use(lambda s: s.add_bank_statement(self.account, statement, "bank.pdf", "Emil"))

    def book(self, statement: Statement) -> None:
        self.use(lambda s: s.add_book_statement(BANK, statement, "bok.pdf", "Emil"))

    def get(self, month: Period = JANUARY) -> AccountReconciliation:
        return self.use(lambda s: s.reconciliation(self.account, month))

    def result(self, month: Period = JANUARY) -> BankReconciliation:
        found = self.get(month).result
        assert isinstance(found, BankReconciliation)
        return found


def save(
    db: Database,
    tenant: UUID,
    opening: Mapping[FinancialYear, str | None],
    vouchers: Sequence[FetchedVoucher],
    at: datetime,
) -> None:
    contents = tuple(
        YearContents(year, {}, None if amount is None else {BANK: kr(amount)}, frozenset())
        for year, amount in opening.items()
    )
    snapshot = Snapshot(tuple(opening), None, tuple(vouchers), at, True, contents)
    with tenant_session(db.sync, tenant) as conn:
        LedgerCopy(conn).save(snapshot)


def new_ctx(db: Database) -> Ctx:
    ctx = Ctx(db, db.new_tenant())
    ctx.account = ctx.use(
        lambda s: s.add_account(
            AccountKind.BANK, "Checkkonto", [BANK], Interval.MONTH, START, "Emil"
        )
    ).id
    return ctx


@pytest.fixture
def ctx(db: Database) -> Ctx:
    return new_ctx(db)


# --- Scenarios ---


@given(
    parsers.parse('att bokföringen är hämtad "{day}" med ingående balans "{amount}" på 1930'),
)
def _(ctx: Ctx, day: str, amount: str) -> None:
    ctx.fetched_at, ctx.opening = day, {Y2027: amount}
    ctx.fetch()


@given(parsers.parse('att 1930 har raden "{label}" på "{amount}" den "{day}"'))
def _(ctx: Ctx, label: str, amount: str, day: str) -> None:
    number, _, text = label.partition(" ")
    ctx.vouchers.append(voucher(number, date.fromisoformat(day), kr(amount), text))
    ctx.fetch()


@given('att 2026 har ingående balans "400,00" och rader på "600,00" på 1930')
def _(ctx: Ctx) -> None:
    ctx.opening = {Y2026: "400,00"}
    ctx.vouchers = [
        voucher("A1", date(2026, 3, 1), kr("700,00")),
        voucher("A2", date(2026, 12, 31), kr("-100,00")),
    ]


@given("att 2027 saknar ingående balanser i Fortnox")
@given("att 2027 är det första året i Fortnox och saknar ingående balanser")
def _(ctx: Ctx) -> None:
    ctx.opening = {y: amount for y, amount in ctx.opening.items() if y != Y2027} | {Y2027: None}
    ctx.fetch()


@given("en godkänd avstämning av 1930 för januari ur kopian")
def _(ctx: Ctx) -> None:
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    figures = ctx.get().figures
    assert figures is not None
    ctx.use(lambda s: s.approve(ctx.account, JANUARY, figures, "Emil"))
    assert ctx.get().status == Status.APPROVED


@given("ett bolag vars bokföring aldrig har hämtats")
def _(ctx: Ctx) -> None:
    pass


@when('kontoutdraget för januari läggs in med samma hyra och utgående saldo "750,00"')
def _(ctx: Ctx) -> None:
    ctx.bank(bank_statement("750,00", Row(date(2027, 1, 20), "HYRA", kr("-250,00"))))


@when('kontoutdraget för januari läggs in utan rader och med utgående saldo "1 000,00"')
def _(ctx: Ctx) -> None:
    ctx.bank(bank_statement("1 000,00"))


@when("avstämningen för januari visas")
def _(ctx: Ctx) -> None:
    ctx.bank(bank_statement("1 000,00"))
    ctx.seen = ctx.get()


@when("en ny hämtning har en rad till på 1930 i januari")
def _(ctx: Ctx) -> None:
    ctx.vouchers.append(voucher("A9", date(2027, 1, 31), kr("5,00")))
    ctx.fetched_at = "2027-02-06"
    ctx.fetch()


@when("huvudboken för 1930 läggs in som fil för januari")
def _(ctx: Ctx) -> None:
    try:
        ctx.book(bank_statement("1 000,00"))
    except ReconciliationRefused as err:
        ctx.code = err.code
        assert "2027-02-05" in str(err)


@then(parsers.parse('är statusen "BALANCED" och bokföringens saldo "{balance}"'))
def _(ctx: Ctx, balance: str) -> None:
    seen = ctx.get()
    assert seen.status == Status.BALANCED
    assert ctx.result().book_balance == kr(balance)
    assert seen.book_source == BookSource(noon("2027-02-05"), OpeningSource.FORTNOX)


@then('är statusen "DIFFERS" och raden "A1 Hyra" finns bara i bokföringen')
def _(ctx: Ctx) -> None:
    assert ctx.get().status == Status.DIFFERS
    unmatched = ctx.result().unmatched
    assert unmatched.in_bank == ()
    assert unmatched.in_book == (Row(date(2027, 1, 19), "A1 Hyra", kr("-250,00")),)


@then(parsers.parse('saknas bokföringen för "{first}" till "{last}"'))
def _(ctx: Ctx, first: str, last: str) -> None:
    assert ctx.seen is not None
    assert ctx.seen.status == Status.MISSING
    days = date.fromisoformat(first), date.fromisoformat(last)
    assert ctx.seen.missing == (Missing(Source.BOOK, *days, BANK),)
    assert ctx.seen.book_source == BookSource(noon("2027-01-20"), OpeningSource.FORTNOX)


@then(parsers.parse('börjar bokföringen på "{amount}", räknat från förra året'))
def _(ctx: Ctx, amount: str) -> None:
    began(ctx, amount, OpeningSource.PREVIOUS_YEAR)


@then(parsers.parse('börjar bokföringen på "{amount}", och svaret säger att det är första året'))
def _(ctx: Ctx, amount: str) -> None:
    began(ctx, amount, OpeningSource.FIRST_YEAR)


def began(ctx: Ctx, amount: str, opening: OpeningSource) -> None:
    seen = ctx.get()
    assert ctx.result().book_balance == kr(amount)  # January has no rows.
    assert seen.book_source is not None and seen.book_source.opening == opening


@then('är statusen "CHANGED"')
def _(ctx: Ctx) -> None:
    assert ctx.get().status == Status.CHANGED


@then('nekas det med felet "ALREADY_FETCHED"')
def _(ctx: Ctx) -> None:
    assert ctx.code == RefusalCode.ALREADY_FETCHED


@then("används den i avstämningen")
def _(ctx: Ctx) -> None:
    ctx.bank(bank_statement("1 000,00"))
    seen = ctx.get()
    assert (seen.status, seen.book_source) == (Status.BALANCED, None)


# --- What the scenarios do not say ---


def test_the_copy_goes_before_a_file_that_was_read_in_earlier(ctx: Ctx) -> None:
    ctx.book(bank_statement("900,00", opening="900,00"))
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    assert ctx.result().book_balance == kr("1 000,00")


def test_a_file_fills_in_the_days_after_the_fetch(ctx: Ctx) -> None:
    ctx.fetched_at = "2027-01-20"
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    # It also has days that the copy has, where the copy decides.
    late = Row(date(2027, 1, 25), "A2 Sen", kr("-40,00"))
    ctx.book(bank_statement("960,00", late, start=date(2027, 1, 10)))
    assert ctx.result().book_balance == kr("960,00")


def test_the_day_of_the_fetch_is_the_swedish_one(ctx: Ctx) -> None:
    at = datetime(2027, 1, 30, 23, 30, tzinfo=UTC)  # Half past midnight on the 31st.
    save(ctx.db, ctx.tenant, ctx.opening, [], at)
    ctx.bank(bank_statement("1 000,00"))
    assert ctx.get().status == Status.BALANCED


def test_an_account_without_an_opening_balance_is_zero_when_others_have_one(ctx: Ctx) -> None:
    contents = (YearContents(Y2027, {}, {OTHER: kr("5,00")}, frozenset()),)
    with tenant_session(ctx.db.sync, ctx.tenant) as conn:
        LedgerCopy(conn).save(Snapshot((Y2027,), None, (), noon("2027-02-05"), True, contents))
    ctx.bank(bank_statement("0,00", opening="0,00"))
    seen = ctx.get()
    assert seen.status == Status.BALANCED
    assert seen.book_source == BookSource(noon("2027-02-05"), OpeningSource.FORTNOX)


def test_a_balance_from_zero_two_years_ago_is_still_said_to_be(ctx: Ctx) -> None:
    ctx.opening = {Y2025: None, Y2026: None, Y2027: None}
    ctx.vouchers = [
        voucher("A1", date(2025, 5, 1), kr("300,00")),
        voucher("A1", date(2026, 5, 1), kr("700,00")),
    ]
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    began(ctx, "1 000,00", OpeningSource.FIRST_YEAR)


def test_a_gap_between_the_years_leaves_the_balance_unknown(ctx: Ctx) -> None:
    ctx.opening = {Y2025: "1 000,00", Y2027: None}
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    seen = ctx.get()
    assert seen.missing == (Missing(Source.BOOK, START, END, BANK),)
    assert seen.book_source is None


def test_a_copy_that_is_not_complete_is_not_used(ctx: Ctx) -> None:
    with tenant_session(ctx.db.sync, ctx.tenant) as conn:
        LedgerCopy(conn).save(Snapshot((Y2027,), None, (), noon("2027-02-05"), False))
    ctx.bank(bank_statement("1 000,00"))
    assert ctx.get().status == Status.MISSING


def test_a_voucher_that_is_gone_from_fortnox_does_not_count(ctx: Ctx) -> None:
    ctx.vouchers = [voucher("A1", date(2027, 1, 5), kr("10,00"))]
    ctx.fetch()
    ctx.vouchers = []
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    assert ctx.get().status == Status.BALANCED


def test_a_row_of_zero_is_not_left_unmatched(ctx: Ctx) -> None:
    empty = VoucherRow(BANK, ZERO, ZERO)
    ctx.vouchers = [FetchedVoucher(Y2027, VoucherNumber("A", 1), date(2027, 1, 5), "Tom", (empty,))]
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    assert ctx.get().status == Status.BALANCED


def test_a_payment_in_transit_follows_to_the_next_month(ctx: Ctx) -> None:
    ctx.vouchers = [voucher("A1", date(2027, 1, 30), kr("-250,00"), "Hyra")]
    ctx.fetched_at = "2027-03-02"
    ctx.fetch()
    ctx.bank(bank_statement("1 000,00"))
    paid = Row(date(2027, 2, 1), "HYRA", kr("-250,00"))
    ctx.bank(bank_statement("750,00", paid, start=date(2027, 2, 1), end=date(2027, 2, 28)))
    assert ctx.get().status == Status.DIFFERS
    assert ctx.get(FEBRUARY).status == Status.BALANCED


def test_the_books_of_another_company_are_never_used(ctx: Ctx, db: Database) -> None:
    other = new_ctx(db)
    other.fetch()
    ctx.bank(bank_statement("1 000,00"))
    seen = ctx.get()
    assert (seen.status, seen.book_source) == (Status.MISSING, None)


days = st.integers(0, 30).map(lambda n: START + timedelta(days=n))
ore = st.integers(-100_000, 100_000).filter(bool)


@settings(max_examples=25, deadline=None)
@for_all(
    st.lists(st.tuples(days, ore), max_size=8),
    st.lists(st.tuples(days, ore), max_size=8),
    st.integers(-500_000, 500_000),
)
def test_the_copy_and_the_same_ledger_as_a_file_agree(
    db: Database,
    in_book: list[tuple[date, int]],
    in_bank: list[tuple[date, int]],
    opening: int,
) -> None:
    from_copy, from_file = new_ctx(db), new_ctx(db)
    from_copy.vouchers = [
        voucher(f"A{n}", day, Money(amount), "Rad") for n, (day, amount) in enumerate(in_book, 1)
    ]
    from_copy.opening = {Y2027: str(Money(opening))}
    from_copy.fetch()
    total = Money(opening + sum(amount for _, amount in in_book))
    rows = tuple(Row(day, f"A{n} Rad", Money(amount)) for n, (day, amount) in enumerate(in_book, 1))
    from_file.book(Statement(START, END, Money(opening), total, rows))
    bank_rows = tuple(Row(day, "", Money(amount)) for day, amount in in_bank)
    closing = Money(sum(amount for _, amount in in_bank))
    for each in (from_copy, from_file):
        each.bank(Statement(START, END, ZERO, closing, bank_rows))
    assert from_copy.result() == from_file.result()
