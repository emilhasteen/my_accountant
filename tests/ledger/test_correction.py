"""Acceptance and property tests for corrections, bound to specs/karna/rattelse.feature."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass, field, replace
from datetime import date

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.correction import (
    CorrectionDetails,
    CorrectionKind,
    CorrectionVoucher,
    correct,
    reverse,
)
from my_accountant.ledger.journal import Journal, JournalEntry
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import Voucher, VoucherRow

scenarios("karna/rattelse.feature")

ZERO = Money(0)
OFFICE = AccountNumber(6110)
POSTAGE = AccountNumber(6250)
BANK = AccountNumber(1930)
DETAILS = CorrectionDetails(
    reason="fel konto",
    corrected_by="Emil",
    corrected_on=date(2026, 4, 2),
    booking_date=date(2026, 4, 1),
)


type Rows = tuple[VoucherRow, ...]


def transfer(debited: AccountNumber, credited: AccountNumber, amount: Money) -> Rows:
    return (VoucherRow(debited, amount, ZERO), VoucherRow(credited, ZERO, amount))


def voucher_with(rows: Rows) -> Voucher:
    return Voucher(
        event_date=date(2026, 3, 14),
        booking_date=date(2026, 3, 15),
        description="Kontorsmaterial",
        counterparty="Pappershandeln AB",
        source_document_ids=("U-1",),
        rows=rows,
    )


ORIGINAL = voucher_with(transfer(OFFICE, BANK, Money(50000)))


def journal_of(*vouchers: Voucher) -> Journal:
    journal = Journal()
    for voucher in vouchers:
        journal.append(voucher)
    return journal


def entry(journal: Journal, entry_id: str) -> JournalEntry:
    [found] = [e for e in journal if e.id == entry_id]
    return found


def journal_entry(voucher: Voucher = ORIGINAL) -> JournalEntry:
    return Journal().append(voucher)


def balance(journal: Journal, account: AccountNumber) -> Money:
    return journal.balances().get(account, ZERO)


def non_zero(journal: Journal) -> dict[AccountNumber, Money]:
    return {account: money for account, money in journal.balances().items() if money != ZERO}


# --- Scenarios ---


@dataclass
class Ctx:
    journal: Journal = field(default_factory=Journal)
    before: list[JournalEntry] = field(default_factory=lambda: [])
    error: ValueError | None = None

    @property
    def correction(self) -> CorrectionVoucher:
        voucher = list(self.journal)[-1].voucher
        assert isinstance(voucher, CorrectionVoucher)
        return voucher


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


def start(ctx: Ctx, entry_id: str, original: Voucher = ORIGINAL) -> None:
    assert ctx.journal.append(original).id == entry_id
    ctx.before = list(ctx.journal)


@given(parsers.re(r'en journal med verifikationen "(?P<entry_id>[^"]+)"$'))
def _(ctx: Ctx, entry_id: str) -> None:
    start(ctx, entry_id)


@given(
    parsers.parse(
        'en journal med verifikationen "{entry_id}" som debiterar {debited:d} '
        'och krediterar {credited:d} med "{amount}"'
    )
)
def _(ctx: Ctx, entry_id: str, debited: int, credited: int, amount: str) -> None:
    rows = transfer(AccountNumber(debited), AccountNumber(credited), Money.parse(amount))
    start(ctx, entry_id, voucher_with(rows))


@given(parsers.parse('en journal med verifikationen "{entry_id}" som redan är rättad'))
def _(ctx: Ctx, entry_id: str) -> None:
    start(ctx, entry_id)
    ctx.journal.append(reverse(entry(ctx.journal, entry_id), DETAILS))
    ctx.before = list(ctx.journal)


@when(parsers.parse('"{entry_id}" rättas med orsaken "{reason}"'))
def _(ctx: Ctx, entry_id: str, reason: str) -> None:
    ctx.journal.append(reverse(entry(ctx.journal, entry_id), replace(DETAILS, reason=reason)))


@when(parsers.parse('"{who}" rättar "{entry_id}" den {day} med orsaken "{reason}"'))
def _(ctx: Ctx, who: str, entry_id: str, day: str, reason: str) -> None:
    details = replace(
        DETAILS, reason=reason, corrected_by=who, corrected_on=date.fromisoformat(day)
    )
    ctx.journal.append(reverse(entry(ctx.journal, entry_id), details))


@when(parsers.parse('"{entry_id}" rättas igen'))
def _(ctx: Ctx, entry_id: str) -> None:
    with pytest.raises(ValueError) as caught:
        ctx.journal.append(reverse(entry(ctx.journal, entry_id), DETAILS))
    ctx.error = caught.value


@when(parsers.parse('bara ersättningen för "{entry_id}" läggs in'))
def _(ctx: Ctx, entry_id: str) -> None:
    _, replacement = correct(entry(ctx.journal, entry_id), ORIGINAL.rows, DETAILS)
    with pytest.raises(ValueError) as caught:
        ctx.journal.append(replacement)
    ctx.error = caught.value


@when(parsers.parse('"{entry_id}" rättas till konto {account:d} med orsaken "{reason}"'))
def _(ctx: Ctx, entry_id: str, account: int, reason: str) -> None:
    original = entry(ctx.journal, entry_id)
    debited, credited = original.voucher.rows
    rows = (replace(debited, account=AccountNumber(account)), credited)
    for voucher in correct(original, rows, replace(DETAILS, reason=reason)):
        ctx.journal.append(voucher)


@when(parsers.parse('någon försöker ta bort eller ändra "{entry_id}"'))
def _(ctx: Ctx, entry_id: str) -> None:
    original = entry(ctx.journal, entry_id)
    with pytest.raises(TypeError):
        del ctx.journal[0]  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        ctx.journal[0] = original  # type: ignore[index]
    with pytest.raises(FrozenInstanceError):
        original.voucher = ORIGINAL  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        original.voucher.description = "Annat"  # type: ignore[misc]


@then(parsers.parse('finns både "{entry_id}" och rättelsen i journalen'))
def _(ctx: Ctx, entry_id: str) -> None:
    assert [e.id for e in ctx.journal] == [entry_id, "V2"]
    assert next(iter(ctx.journal)) == ctx.before[0]


@then(parsers.parse('pekar rättelsen på "{entry_id}"'))
def _(ctx: Ctx, entry_id: str) -> None:
    assert ctx.correction.corrects == entry_id
    assert ctx.correction.kind == CorrectionKind.REVERSAL


@then(parsers.parse('går rättelsen att hitta från "{entry_id}"'))
def _(ctx: Ctx, entry_id: str) -> None:
    assert list(ctx.journal.corrections_of(entry_id)) == [entry(ctx.journal, "V2")]


@then(parsers.parse("är saldot på {first:d} och {second:d} noll"))
def _(ctx: Ctx, first: int, second: int) -> None:
    assert balance(ctx.journal, AccountNumber(first)) == ZERO
    assert balance(ctx.journal, AccountNumber(second)) == ZERO


@then(parsers.parse('är saldot på {empty:d} noll och saldot på {account:d} "{amount}"'))
def _(ctx: Ctx, empty: int, account: int, amount: str) -> None:
    assert balance(ctx.journal, AccountNumber(empty)) == ZERO
    assert balance(ctx.journal, AccountNumber(account)) == Money.parse(amount)


@then(parsers.parse('anger rättelsen att "{who}" gjorde den {day}'))
def _(ctx: Ctx, who: str, day: str) -> None:
    assert ctx.correction.corrected_by == who
    assert ctx.correction.corrected_on == date.fromisoformat(day)


@then(parsers.parse('är rättelsens beskrivning "{description}"'))
def _(ctx: Ctx, description: str) -> None:
    assert ctx.correction.description == description


@then("avvisas rättelsen och journalen är oförändrad")
def _(ctx: Ctx) -> None:
    assert ctx.error is not None
    assert list(ctx.journal) == ctx.before


@then("finns det inget sätt att göra det")
def _(ctx: Ctx) -> None:
    public = {name for name in dir(ctx.journal) if not name.startswith("_")}
    assert public == {"append", "balances", "corrections_of"}
    assert list(ctx.journal) == ctx.before


# --- Invariants ---

accounts = st.integers(min_value=1000, max_value=8999).map(AccountNumber)
amounts = st.integers(min_value=1, max_value=10**11).map(Money)


@st.composite
def vouchers(draw: st.DrawFn) -> Voucher:
    pairs = draw(st.lists(st.tuples(accounts, accounts, amounts), min_size=1, max_size=4))
    return voucher_with(tuple(row for pair in pairs for row in transfer(*pair)))


@for_all(st.lists(vouchers(), max_size=4), vouchers(), st.lists(vouchers(), max_size=4))
def test_a_reversed_voucher_leaves_the_balances_as_if_never_booked(
    before: list[Voucher], mistake: Voucher, after: list[Voucher]
) -> None:
    journal = journal_of(*before)
    original = journal.append(mistake)
    for voucher in after:
        journal.append(voucher)
    journal.append(reverse(original, DETAILS))
    assert non_zero(journal) == non_zero(journal_of(*before, *after))


@for_all(vouchers(), vouchers())
def test_a_corrected_voucher_gives_the_balances_of_the_right_one(
    mistake: Voucher, right: Voucher
) -> None:
    journal = Journal()
    for voucher in correct(journal.append(mistake), right.rows, DETAILS):
        journal.append(voucher)
    assert non_zero(journal) == non_zero(journal_of(right))


# --- Rules from the spec without a scenario ---


def test_a_correction_follows_the_original_and_is_booked_on_its_own_date() -> None:
    [reversal, replacement] = correct(
        journal_entry(), transfer(POSTAGE, BANK, Money(50000)), DETAILS
    )
    assert [reversal.kind, replacement.kind] == ["REVERSAL", "REPLACEMENT"]
    for voucher in (reversal, replacement):
        assert voucher.corrects == "V1"
        assert voucher.corrected_by == "Emil"
        assert voucher.corrected_on == date(2026, 4, 2)
        assert voucher.booking_date == date(2026, 4, 1)
        assert voucher.description == "Rättelse av V1: fel konto"
        assert voucher.event_date == ORIGINAL.event_date
        assert voucher.counterparty == ORIGINAL.counterparty
        assert voucher.source_document_ids == ORIGINAL.source_document_ids


def test_the_reason_for_an_omitted_counterparty_follows_the_original() -> None:
    original = replace(ORIGINAL, counterparty=None, counterparty_omitted_reason="Avskrivning")
    correction = reverse(journal_entry(original), DETAILS)
    assert correction.counterparty is None
    assert correction.counterparty_omitted_reason == "Avskrivning"


def test_a_reversal_swaps_debit_and_credit_on_every_row() -> None:
    rows = reverse(journal_entry(), DETAILS).rows
    assert rows == (
        VoucherRow(OFFICE, debit=ZERO, credit=Money(50000)),
        VoucherRow(BANK, debit=Money(50000), credit=ZERO),
    )


def test_unbalanced_new_rows_are_rejected() -> None:
    rows = (VoucherRow(POSTAGE, Money(100), ZERO), VoucherRow(BANK, ZERO, Money(50)))
    with pytest.raises(ValueError):
        correct(journal_entry(), rows, DETAILS)


@pytest.mark.parametrize("blank", ["", "  "])
def test_reason_and_who_cannot_be_blank(blank: str) -> None:
    with pytest.raises(ValueError):
        replace(DETAILS, reason=blank)
    with pytest.raises(ValueError):
        replace(DETAILS, corrected_by=blank)
    with pytest.raises(ValueError):
        replace(reverse(journal_entry(), DETAILS), corrected_by=blank)
