"""Acceptance and property tests for reconciliation, bound to specs/karna/avstamning.feature.

Interface under test, in ``ledger.reconciliation``:

* ``Row(date, text, amount, balance=None)``. An amount in the ledger is debit minus credit,
  so that it has the same sign as in the bank.
* ``Statement(start, end, opening, closing, rows)`` checks itself. The rows may be oldest or
  newest first. ``book_statement(start, end, opening, rows)`` computes ``closing``, and
  refuses an ``opening`` that is None.
* ``Subledger(kind, as_of, total, rows)`` checks its total. ``total`` is positive both for what
  customers owe and for what the business owes.
* ``reconcile_bank(bank, book, carried, groups)``. ``carried`` is the ``unmatched`` of the
  reconciliation before. A ``Group(in_bank, in_book)`` is rows that a person has paired.
  ``opening_difference`` is what the carried rows do not explain.
* ``reconcile_subledger(subledger, book)`` takes one statement for each ledger account.
* ``is_balanced`` is stricter than a difference of zero: nothing may be unmatched either.
* ``due_accounts(accounts, month, financial_years, method)``.
* ``ReconciliationError`` (a ``ValueError``) has ``code``, ``difference`` and ``row``. The
  difference is what the document says minus what its rows add up to.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from random import Random

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.calendar import Interval
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, Period, YearDeviation
from my_accountant.ledger.reconciliation import (
    MATCH_DAYS,
    AccountKind,
    BankReconciliation,
    Group,
    ReconciliationAccount,
    ReconciliationError,
    ReconciliationErrorCode,
    Row,
    Statement,
    Subledger,
    SubledgerReconciliation,
    SubledgerRow,
    Unmatched,
    book_statement,
    due_accounts,
    reconcile_bank,
    reconcile_subledger,
)
from my_accountant.rules.booking import AccountingMethod

scenarios("karna/avstamning.feature")

DAY = timedelta(days=1)
ZERO = Money(0)
NOTHING = Unmatched((), ())
JANUARY = (date(2027, 1, 1), date(2027, 1, 31))
FEBRUARY = (date(2027, 2, 1), date(2027, 2, 28))
YEAR_2027 = FinancialYear(date(2027, 1, 1), date(2027, 12, 31), CompanyForm.AB)
MONTHS_2027 = YEAR_2027.periods()


def kr(text: str) -> Money:
    return Money.parse(text)


def total(rows: Sequence[Row]) -> Money:
    return sum((row.amount for row in rows), ZERO)


def statement(
    rows: Sequence[Row] = (), days: tuple[date, date] = JANUARY, opening: Money = ZERO
) -> Statement:
    return Statement(*days, opening, opening + total(rows), tuple(rows))


def row(day: str, amount: str, text: str = "", balance: str | None = None) -> Row:
    return Row(date.fromisoformat(day), text, kr(amount), kr(balance) if balance else None)


def account(
    kind: AccountKind = AccountKind.BANK,
    *numbers: int,
    interval: Interval = Interval.MONTH,
    valid_from: date = JANUARY[0],
    valid_to: date | None = None,
) -> ReconciliationAccount:
    accounts = tuple(AccountNumber(n) for n in numbers or (1930,))
    name = "/".join(str(a.value) for a in accounts)
    return ReconciliationAccount(name, kind, name, accounts, interval, valid_from, valid_to)


def refused(make: Callable[[], object]) -> ReconciliationError:
    with pytest.raises(ReconciliationError) as caught:
        make()
    return caught.value


# --- Scenarios ---


@dataclass
class Ctx:
    bank: list[Row] = field(default_factory=lambda: [])
    book: list[Row] = field(default_factory=lambda: [])
    later_bank: list[Row] = field(default_factory=lambda: [])
    opening: Money | None = ZERO
    groups: list[Group] = field(default_factory=lambda: [])
    subledger: Callable[[], Subledger] | None = None
    ledger_balance: Money = ZERO
    make: Callable[[], object] = lambda: None
    method: AccountingMethod = AccountingMethod.ACCRUAL
    accounts: list[ReconciliationAccount] = field(default_factory=lambda: [])
    due: dict[Period, list[str]] = field(default_factory=lambda: {})
    results: list[BankReconciliation | SubledgerReconciliation] = field(default_factory=lambda: [])
    error: ReconciliationError | None = None

    @property
    def bank_result(self) -> BankReconciliation:
        found = self.results[0]
        assert isinstance(found, BankReconciliation)
        return found

    def reconcile(self) -> None:
        try:
            if self.subledger:
                book = statement(opening=self.ledger_balance)
                self.results.append(reconcile_subledger(self.subledger(), [book]))
            else:
                book = book_statement(*JANUARY, self.opening, self.book)
                self.results.append(
                    reconcile_bank(statement(self.bank), book, NOTHING, self.groups)
                )
        except ReconciliationError as err:
            self.error = err


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given(parsers.parse('att kontoutdraget för 1930 slutar på "{amount}" den "2027-01-31"'))
def _(ctx: Ctx, amount: str) -> None:
    ctx.bank = [row("2027-01-31", amount, "Insättning")]


@given(parsers.parse('att bokföringen har saldot "{amount}" på 1930 samma dag'))
def _(ctx: Ctx, amount: str) -> None:
    ctx.book = [row("2027-01-31", amount, "Kundbetalning")]


@given(
    parsers.parse(
        'att bokföringen och banken är lika utom en bankavgift på "{fee}" på kontoutdraget'
    )
)
def _(ctx: Ctx, fee: str) -> None:
    ctx.book = [row("2027-01-10", "2 000,00"), row("2027-01-20", "-350,00")]
    ctx.bank = [*ctx.book, row("2027-01-31", fee, "Bankavgift")]


@given('att en betalning på "-5 000,00" är bokförd "2027-01-31" och dras på banken "2027-02-01"')
def _(ctx: Ctx) -> None:
    ctx.book = [row("2027-01-31", "-5 000,00", "Leverantören AB")]
    ctx.later_bank = [row("2027-02-01", "-5 000,00", "LEVERANTOREN")]


@given(
    parsers.parse(
        'en insättning på "{deposit}" på banken och bokförda inbetalningar på "{one}" och "{two}"'
    )
)
def _(ctx: Ctx, deposit: str, one: str, two: str) -> None:
    ctx.bank = [row("2027-01-15", deposit, "Bankgirot")]
    ctx.book = [row("2027-01-15", one, "Kund 1"), row("2027-01-15", two, "Kund 2")]


@given(
    parsers.parse('en insättning på "{deposit}" på banken och en bokförd inbetalning på "{amount}"')
)
def _(ctx: Ctx, deposit: str, amount: str) -> None:
    ctx.bank = [row("2027-01-15", deposit)]
    ctx.book = [row("2027-01-15", amount)]


@given(
    parsers.parse(
        'ett kontoutdrag med ingående saldo "{opening}", en rad på "{amount}"'
        ' och utgående saldo "{closing}"'
    )
)
def _(ctx: Ctx, opening: str, amount: str, closing: str) -> None:
    rows = (row("2027-01-15", amount),)
    ctx.make = lambda: Statement(*JANUARY, kr(opening), kr(closing), rows)


@given(parsers.re(r'en (?P<kind>\w+)reskontra per "(?P<day>.+?)"( med summan "(?P<amount>.+)")?'))
def _(ctx: Ctx, kind: str, day: str, amount: str | None) -> None:
    kinds = {"kund": AccountKind.RECEIVABLES, "leverantörs": AccountKind.PAYABLES}
    remaining = kr(amount or "100,00")
    rows = (SubledgerRow("Motparten AB", "1001", remaining, None),)
    ctx.subledger = lambda: Subledger(kinds[kind], date.fromisoformat(day), remaining, rows)


@given(parsers.re(r'att (2440|1510) har "(?P<amount>.+)" i (?P<side>kredit|debet) samma dag'))
def _(ctx: Ctx, amount: str, side: str) -> None:
    ctx.ledger_balance = kr(amount) if side == "debet" else -kr(amount)


@given('ett bolag med kontantmetoden och räkenskapsår som slutar "2027-12-31"')
def _(ctx: Ctx) -> None:
    ctx.method = AccountingMethod.CASH
    ctx.accounts = [
        account(AccountKind.BANK, 1930),
        account(AccountKind.RECEIVABLES, 1510),
        account(AccountKind.PAYABLES, 2440),
    ]


@given('ett sparkonto på 1940 som stäms av varje år och räkenskapsår som slutar "2027-12-31"')
def _(ctx: Ctx) -> None:
    ctx.accounts = [account(AccountKind.BANK, 1940, interval=Interval.YEAR)]


@given("att den ingående balansen för 1930 saknas")
def _(ctx: Ctx) -> None:
    ctx.opening = None


@when("januari stäms av")
@when("den används för januari 2027")
def _(ctx: Ctx) -> None:
    ctx.reconcile()


@when("januari och sedan februari stäms av")
def _(ctx: Ctx) -> None:
    ctx.reconcile()
    january = ctx.bank_result
    bank = statement(ctx.later_bank, FEBRUARY, january.bank_balance)
    book = book_statement(*FEBRUARY, january.book_balance, [])
    ctx.results.append(reconcile_bank(bank, book, january.unmatched, []))


@when("Emil parar ihop dem")
def _(ctx: Ctx) -> None:
    ctx.groups = [Group(tuple(ctx.bank), tuple(ctx.book))]
    ctx.reconcile()


@when("det läses in")
def _(ctx: Ctx) -> None:
    ctx.error = refused(ctx.make)


@when("det räknas fram vad som ska stämmas av varje månad under 2027")
def _(ctx: Ctx) -> None:
    for month in MONTHS_2027:
        due = due_accounts(ctx.accounts, month, [YEAR_2027], ctx.method)
        ctx.due[month] = [a.name for a in due]


@then("stämmer 1930 utan avvikelse")
@then("stämmer leverantörsreskontran utan avvikelse")
@then("februari stämmer utan avvikelse")
def _(ctx: Ctx) -> None:
    assert ctx.results[-1].difference == ZERO
    assert ctx.results[-1].is_balanced


@then(parsers.parse('är avvikelsen "{amount}"'))
def _(ctx: Ctx, amount: str) -> None:
    assert ctx.results[-1].difference == kr(amount)
    assert not ctx.results[-1].is_balanced


@then(parsers.parse('raden "{text}" finns bara på banken'))
def _(ctx: Ctx, text: str) -> None:
    assert [r.text for r in ctx.bank_result.unmatched.in_bank] == [text]
    assert ctx.bank_result.unmatched.in_book == ()


@then("finns betalningen bara i bokföringen i januari")
def _(ctx: Ctx) -> None:
    assert ctx.bank_result.unmatched == Unmatched((), tuple(ctx.book))


@then("är alla tre raderna matchade")
def _(ctx: Ctx) -> None:
    assert ctx.bank_result.unmatched == NOTHING
    assert ctx.bank_result.is_balanced


@then("underkänns det och raderna är fortfarande omatchade")
def _(ctx: Ctx) -> None:
    assert ctx.error is not None
    assert ctx.error.code == ReconciliationErrorCode.UNEQUAL_GROUP
    ctx.groups = []
    ctx.reconcile()
    assert ctx.bank_result.unmatched == Unmatched(tuple(ctx.bank), tuple(ctx.book))


@then(parsers.re(r'underkänns de[tn] med felet "(?P<code>\w+)"( och skillnaden "(?P<amount>.+)")?'))
def _(ctx: Ctx, code: str, amount: str | None) -> None:
    assert ctx.error is not None
    assert ctx.error.code == code
    assert amount is None or ctx.error.difference == kr(amount)
    assert not ctx.results


@then("finns reskontrorna bara med i december")
def _(ctx: Ctx) -> None:
    for name in ("1510", "2440"):
        assert [m for m, names in ctx.due.items() if name in names] == [Period(2027, 12)]


@then("bankkontot finns med varje månad")
def _(ctx: Ctx) -> None:
    assert all("1930" in names for names in ctx.due.values())


@then("finns 1940 bara med i december")
def _(ctx: Ctx) -> None:
    assert [m for m, names in ctx.due.items() if names] == [Period(2027, 12)]


# --- What a statement and a subledger must be ---


@pytest.mark.parametrize("newest_first", [False, True])
def test_the_balance_on_each_row_is_checked_in_either_order(newest_first: bool) -> None:
    good = [
        row("2027-01-05", "100,00", balance="1 100,00"),
        row("2027-01-05", "50,00"),
        row("2027-01-07", "-200,00", balance="950,00"),
    ]
    rows = good[::-1] if newest_first else good
    assert Statement(*JANUARY, kr("1 000,00"), kr("950,00"), tuple(rows)).rows == tuple(rows)


def test_two_misread_amounts_that_cancel_out_are_found_by_the_balances() -> None:
    wrong = row("2027-01-05", "110,00", balance="1 100,00")
    rows = (wrong, row("2027-01-07", "-210,00", balance="900,00"))
    error = refused(lambda: Statement(*JANUARY, kr("1 000,00"), kr("900,00"), rows))
    assert error.code == ReconciliationErrorCode.DOES_NOT_ADD_UP
    assert (error.row, error.difference) == (wrong, kr("-10,00"))


@pytest.mark.parametrize("day", ["2026-12-31", "2027-02-01"])
def test_a_row_outside_the_days_of_the_statement_is_refused(day: str) -> None:
    outside = row(day, "100,00")
    error = refused(lambda: statement([outside]))
    assert error.code == ReconciliationErrorCode.DATE_OUTSIDE_STATEMENT
    assert error.row == outside


def test_a_subledger_must_add_up_and_a_credit_note_is_negative() -> None:
    rows = (
        SubledgerRow("Kund A", "1001", kr("1 000,00"), date(2027, 2, 10)),
        SubledgerRow("Kund A", "1002", kr("-250,00"), None),
    )
    subledger = Subledger(AccountKind.RECEIVABLES, JANUARY[1], kr("750,00"), rows)
    assert subledger.total == kr("750,00")
    error = refused(lambda: Subledger(AccountKind.RECEIVABLES, JANUARY[1], kr("800,00"), rows))
    assert error.code == ReconciliationErrorCode.DOES_NOT_ADD_UP
    assert error.difference == kr("50,00")


# --- Reconciling ---


def test_a_subledger_is_compared_with_all_its_accounts_together() -> None:
    rows = (SubledgerRow("Kund A", "1001", kr("900,00"), None),)
    subledger = Subledger(AccountKind.RECEIVABLES, JANUARY[1], kr("900,00"), rows)
    book = [statement(opening=kr("1 000,00")), statement(opening=kr("-100,00"))]
    result = reconcile_subledger(subledger, book)
    assert (result.subledger_balance, result.book_balance) == (kr("900,00"), kr("900,00"))
    assert result.is_balanced


def test_the_bank_and_the_ledger_must_cover_the_same_days() -> None:
    error = refused(lambda: reconcile_bank(statement(), statement(days=FEBRUARY), NOTHING, []))
    assert error.code == ReconciliationErrorCode.WRONG_DATE


@pytest.mark.parametrize(("days", "matched"), [(MATCH_DAYS, True), (MATCH_DAYS + 1, False)])
def test_rows_match_within_a_few_days(days: int, matched: bool) -> None:
    bank = Row(date(2027, 1, 10) + days * DAY, "", kr("100,00"))
    book = row("2027-01-10", "100,00")
    result = reconcile_bank(statement([bank]), statement([book]), NOTHING, [])
    assert (result.unmatched == NOTHING) is matched
    assert result.difference == ZERO
    assert result.is_balanced is matched


def test_the_nearest_day_is_matched_first() -> None:
    near, far = row("2027-01-10", "-99,00", "nära"), row("2027-01-07", "-99,00", "långt bort")
    result = reconcile_bank(
        statement([row("2027-01-11", "-99,00")]), statement([far, near]), NOTHING, []
    )
    assert result.unmatched == Unmatched((), (far,))


def test_a_group_can_only_have_rows_that_are_there_and_each_only_once() -> None:
    deposit, payment = row("2027-01-15", "100,00"), row("2027-01-20", "100,00")
    group = Group((deposit,), (payment,))
    for groups in ([Group((deposit,), (deposit,))], [group, group]):
        error = refused(
            lambda groups=groups: reconcile_bank(
                statement([deposit]), statement([payment]), NOTHING, groups
            )
        )
        assert error.code == ReconciliationErrorCode.UNKNOWN_ROW


def test_a_difference_from_before_is_told_apart_from_the_rows() -> None:
    result = reconcile_bank(
        statement(opening=kr("500,00")), statement(opening=kr("450,00")), NOTHING, []
    )
    assert result.opening_difference == result.difference == kr("50,00")
    assert not result.is_balanced


# --- What is due ---


def due(
    *accounts: ReconciliationAccount,
    years: Sequence[FinancialYear] = (YEAR_2027,),
    method: AccountingMethod = AccountingMethod.ACCRUAL,
) -> list[int]:
    """The months of 2027 when something is due."""
    return [m.month for m in MONTHS_2027 if due_accounts(accounts, m, years, method)]


def test_each_quarter_and_a_financial_year_that_is_not_the_calendar_year() -> None:
    years = [
        FinancialYear(date(2026, 7, 1), date(2027, 6, 30), CompanyForm.AB),
        FinancialYear(date(2027, 7, 1), date(2028, 6, 30), CompanyForm.AB),
    ]
    assert due(account(interval=Interval.QUARTER)) == [3, 6, 9, 12]
    assert due(account(interval=Interval.YEAR), years=years) == [6]
    assert due(account(AccountKind.PAYABLES, 2440), years=years, method=AccountingMethod.CASH) == [
        6
    ]


def test_the_last_month_of_a_business_that_ceases_is_the_end_of_its_year() -> None:
    ceased = FinancialYear(
        date(2027, 1, 1), date(2027, 5, 14), CompanyForm.AB, YearDeviation.CEASED
    )
    yearly = account(interval=Interval.YEAR)
    assert due_accounts([yearly], Period(2027, 5), [ceased], AccountingMethod.ACCRUAL) == [yearly]


def test_an_account_is_only_due_while_it_is_valid() -> None:
    assert due(account(valid_from=date(2027, 3, 15), valid_to=date(2027, 5, 31))) == [3, 4, 5]


def test_a_month_without_a_known_financial_year_is_refused_and_not_guessed() -> None:
    with pytest.raises(ValueError, match="räkenskapsår"):
        due_accounts(
            [account(interval=Interval.YEAR)],
            Period(2028, 1),
            [YEAR_2027],
            AccountingMethod.ACCRUAL,
        )


@pytest.mark.parametrize(
    ("kind", "numbers"),
    [
        (AccountKind.BANK, (1930, 1940)),
        (AccountKind.BANK, (6570,)),
        (AccountKind.RECEIVABLES, (1510, 1510)),
    ],
)
def test_impossible_accounts_are_refused(kind: AccountKind, numbers: tuple[int, ...]) -> None:
    with pytest.raises(ValueError):
        account(kind, *numbers)


# --- Invariants ---

# Few amounts and days, so that many rows look like each other.
_rows = st.lists(
    st.builds(
        Row,
        st.dates(*JANUARY),
        st.sampled_from(["", "Hyra", "Swish"]),
        st.sampled_from([Money(ore) for ore in (-20000, -10000, 10000, 20000, 5)]),
    ),
    max_size=12,
)
_money = st.integers(-(10**12), 10**12).map(Money)


@for_all(_rows, _rows, _rows, _rows, _money, _money)
def test_the_difference_is_always_explained_by_the_rows_and_what_was_before(
    bank: list[Row],
    book: list[Row],
    before_bank: list[Row],
    before_book: list[Row],
    bank_opening: Money,
    book_opening: Money,
) -> None:
    carried = Unmatched(tuple(before_bank), tuple(before_book))
    result = reconcile_bank(
        statement(bank, opening=bank_opening),
        statement(book, opening=book_opening),
        carried,
        [],
    )
    left = result.unmatched
    assert result.difference == result.bank_balance - result.book_balance
    assert result.difference == (
        result.opening_difference + total(left.in_bank) - total(left.in_book)
    )
    # No row is matched twice or made up, and as many are matched on each side.
    matched_bank = Counter(bank + before_bank)
    matched_bank.subtract(left.in_bank)
    matched_book = Counter(book + before_book)
    matched_book.subtract(left.in_book)
    assert min([0, *matched_bank.values(), *matched_book.values()]) == 0
    amounts = [
        sorted(r.amount for r in matched.elements()) for matched in (matched_bank, matched_book)
    ]
    assert amounts[0] == amounts[1]


@for_all(_rows, _rows, st.randoms(use_true_random=False))
def test_the_order_in_the_file_does_not_matter(
    bank: list[Row], book: list[Row], random: Random
) -> None:
    shuffled_bank, shuffled_book = list(bank), list(book)
    random.shuffle(shuffled_bank)
    random.shuffle(shuffled_book)
    first = reconcile_bank(statement(bank), statement(book), NOTHING, [])
    second = reconcile_bank(statement(shuffled_bank), statement(shuffled_book), NOTHING, [])
    assert first == second


@for_all(_rows.filter(bool), st.data(), st.integers(-(10**9), 10**9).filter(bool))
def test_a_misread_amount_never_gives_a_statement(
    rows: list[Row], data: st.DataObject, error: int
) -> None:
    right = statement(rows)
    index = data.draw(st.integers(0, len(rows) - 1))
    misread = Row(rows[index].date, rows[index].text, rows[index].amount + Money(error))
    wrong = (*rows[:index], misread, *rows[index + 1 :])
    refusal = refused(
        lambda: Statement(right.start, right.end, right.opening, right.closing, wrong)
    )
    assert refusal.code == ReconciliationErrorCode.DOES_NOT_ADD_UP
    assert refusal.difference == Money(-error)
