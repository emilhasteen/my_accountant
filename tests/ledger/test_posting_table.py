"""Acceptance and property tests, bound to specs/karna/konteringstabell.feature."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.posting_table import PostingTable, PostingTableRow, posting_table
from my_accountant.ledger.voucher import Voucher, VoucherRow

scenarios("karna/konteringstabell.feature")

ZERO = Money(0)
POSTAGE = AccountNumber(6250)
BANK = AccountNumber(1930)
EVENT_DATE = date(2026, 3, 14)
BOOKING_DATE = date(2026, 3, 16)


def debit(ore: int, account: AccountNumber = POSTAGE) -> VoucherRow:
    return VoucherRow(account, debit=Money(ore), credit=ZERO)


def credit(ore: int, account: AccountNumber = BANK) -> VoucherRow:
    return VoucherRow(account, debit=ZERO, credit=Money(ore))


def voucher_with(*rows: VoucherRow) -> Voucher:
    return Voucher(
        event_date=EVENT_DATE,
        booking_date=BOOKING_DATE,
        description="Frimärken",
        counterparty="Postombudet AB",
        source_document_ids=("U-1",),
        rows=rows,
    )


# --- Scenarios ---


@dataclass
class Ctx:
    voucher: Voucher = field(default_factory=lambda: voucher_with(debit(50000), credit(50000)))
    names: dict[AccountNumber, str] = field(default_factory=lambda: {})
    table: PostingTable | None = None

    def row(self, account: str) -> PostingTableRow:
        assert self.table is not None
        [row] = [r for r in self.table.rows if r.account == AccountNumber.parse(account)]
        return row


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given(
    parsers.parse(
        'en verifikation med {amount} kr i debet på {debit_account} "{debit_name}" '
        'och i kredit på {credit_account} "{credit_name}"'
    )
)
def _(
    ctx: Ctx,
    amount: str,
    debit_account: str,
    debit_name: str,
    credit_account: str,
    credit_name: str,
) -> None:
    ore = Money.parse(amount).ore
    on_debit, on_credit = AccountNumber.parse(debit_account), AccountNumber.parse(credit_account)
    ctx.voucher = voucher_with(debit(ore, on_debit), credit(ore, on_credit))
    ctx.names = {on_debit: debit_name, on_credit: credit_name}


@given(parsers.parse("en verifikation med en rad på {account}, som saknar namn"))
def _(ctx: Ctx, account: str) -> None:
    ctx.voucher = voucher_with(debit(50000, AccountNumber.parse(account)), credit(50000))
    ctx.names = {BANK: "Bank"}


@when("tabellen tas fram")
def _(ctx: Ctx) -> None:
    ctx.table = posting_table(ctx.voucher, ctx.names)


@then(parsers.parse('har den raden {account} "{name}" med {amount} kr i debet'))
def _(ctx: Ctx, account: str, name: str, amount: str) -> None:
    expected = PostingTableRow(AccountNumber.parse(account), name, Money.parse(amount), None)
    assert ctx.row(account) == expected


@then(parsers.parse('har den raden {account} "{name}" med {amount} kr i kredit'))
def _(ctx: Ctx, account: str, name: str, amount: str) -> None:
    expected = PostingTableRow(AccountNumber.parse(account), name, None, Money.parse(amount))
    assert ctx.row(account) == expected


@then(parsers.parse("är summan {debit_sum} kr i debet och {credit_sum} kr i kredit"))
def _(ctx: Ctx, debit_sum: str, credit_sum: str) -> None:
    assert ctx.table is not None
    assert ctx.table.total_debit == Money.parse(debit_sum)
    assert ctx.table.total_credit == Money.parse(credit_sum)


@then(parsers.parse("är namnet tomt för {account}"))
def _(ctx: Ctx, account: str) -> None:
    assert ctx.row(account).account_name is None
    assert ctx.row("1930").account_name == "Bank"


# --- Invariants ---

amounts = st.lists(st.integers(min_value=1, max_value=10**11), min_size=1, max_size=8)
accounts = st.integers(min_value=1000, max_value=8999).map(AccountNumber)


@st.composite
def vouchers(draw: st.DrawFn) -> Voucher:
    """The same total, split independently into debit rows and credit rows, in any order."""
    debits = draw(amounts)
    total = sum(debits)
    cuts = draw(st.sets(st.integers(min_value=1, max_value=total), max_size=7)) - {total}
    credits = [high - low for low, high in pairwise([0, *sorted(cuts), total])]
    rows = [debit(ore, draw(accounts)) for ore in debits]
    rows += [credit(ore, draw(accounts)) for ore in credits]
    return voucher_with(*draw(st.permutations(rows)))


@for_all(vouchers())
def test_the_table_has_the_same_rows_in_the_same_order(voucher: Voucher) -> None:
    table = posting_table(voucher, {})
    shown = [(r.account, r.debit or ZERO, r.credit or ZERO) for r in table.rows]
    assert shown == [(r.account, r.debit, r.credit) for r in voucher.rows]


@for_all(vouchers())
def test_the_unused_side_is_empty_and_never_zero(voucher: Voucher) -> None:
    for row in posting_table(voucher, {}).rows:
        assert (row.debit is None) != (row.credit is None)
        assert ZERO not in (row.debit, row.credit)


@for_all(vouchers())
def test_the_totals_are_equal_and_those_of_the_voucher(voucher: Voucher) -> None:
    table = posting_table(voucher, {})
    assert table.total_debit == table.total_credit
    assert table.total_debit == sum((r.debit for r in voucher.rows), ZERO)
    assert table.total_credit == sum((r.credit for r in voucher.rows), ZERO)


# --- The rest of the interface ---


def test_the_table_has_the_booking_date_and_the_text_of_the_voucher() -> None:
    table = posting_table(voucher_with(debit(100), credit(100)), {})
    assert table.booking_date == BOOKING_DATE
    assert table.description == "Frimärken"


def test_rows_on_the_same_account_are_not_merged() -> None:
    table = posting_table(voucher_with(debit(100), debit(200), credit(300)), {POSTAGE: "Porto"})
    assert [(r.account_name, r.debit) for r in table.rows] == [
        ("Porto", Money(100)),
        ("Porto", Money(200)),
        (None, None),
    ]
