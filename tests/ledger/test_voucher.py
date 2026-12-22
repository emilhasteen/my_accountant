"""Acceptance and property tests for vouchers, bound to specs/karna/verifikation.feature."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass, field, replace
from datetime import date
from itertools import pairwise

import pytest
from hypothesis import assume
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import (
    Voucher,
    VoucherDraft,
    VoucherError,
    VoucherRow,
    validate_voucher,
)

scenarios("karna/verifikation.feature")

ZERO = Money(0)
OFFICE = AccountNumber(6110)
BANK = AccountNumber(1930)


def debit(ore: int, account: AccountNumber = OFFICE) -> VoucherRow:
    return VoucherRow(account, debit=Money(ore), credit=ZERO)


def credit(ore: int, account: AccountNumber = BANK) -> VoucherRow:
    return VoucherRow(account, debit=ZERO, credit=Money(ore))


def draft_with(*rows: VoucherRow) -> VoucherDraft:
    return VoucherDraft(
        event_date=date(2026, 3, 14),
        booking_date=date(2026, 3, 14),
        description="Kontorsmaterial",
        counterparty="Pappershandeln AB",
        source_document_ids=("U-1",),
        rows=rows,
    )


BALANCED = draft_with(debit(50000), credit(50000))


def errors_of(draft: VoucherDraft) -> list[VoucherError]:
    result = validate_voucher(draft)
    assert not isinstance(result, Voucher)
    return result


def codes_of(draft: VoucherDraft) -> list[str]:
    return [error.code for error in errors_of(draft)]


# --- Scenarios ---


@dataclass
class Ctx:
    source_id: str = ""
    counterparty: str = ""
    draft: VoucherDraft = BALANCED
    result: Voucher | list[VoucherError] = field(default_factory=lambda: [])


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given(parsers.parse('ett underlag med id "{source_id}"'))
def _(ctx: Ctx, source_id: str) -> None:
    ctx.source_id = source_id


@given(parsers.parse('motparten "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.counterparty = name


@given(parsers.parse('ett utkast "{description}" daterat "{day}" med raderna'))
def _(ctx: Ctx, description: str, day: str, datatable: list[list[str]]) -> None:
    rows = [
        VoucherRow(
            AccountNumber.parse(account),
            debit=Money.parse(debit_text or "0"),
            credit=Money.parse(credit_text or "0"),
        )
        for account, debit_text, credit_text in datatable[1:]
    ]
    ctx.draft = VoucherDraft(
        event_date=date.fromisoformat(day),
        booking_date=date.fromisoformat(day),
        description=description,
        counterparty=ctx.counterparty,
        source_document_ids=(ctx.source_id,),
        rows=tuple(rows),
    )


@given("ett balanserat utkast utan beskrivning")
def _(ctx: Ctx) -> None:
    ctx.draft = replace(BALANCED, description="")


@given("ett balanserat utkast utan motpart")
def _(ctx: Ctx) -> None:
    ctx.draft = replace(BALANCED, counterparty=None)


@given(parsers.parse('ett balanserat utkast utan motpart med skälet "{reason}"'))
def _(ctx: Ctx, reason: str) -> None:
    ctx.draft = replace(BALANCED, counterparty=None, counterparty_omitted_reason=reason)


@given("ett balanserat utkast med en extra rad utan belopp")
def _(ctx: Ctx) -> None:
    ctx.draft = replace(BALANCED, rows=(*BALANCED.rows, debit(0)))


@given("ett balanserat utkast utan underlag")
def _(ctx: Ctx) -> None:
    ctx.draft = replace(BALANCED, source_document_ids=())


@given("ett balanserat utkast där ett underlag har tomt id")
def _(ctx: Ctx) -> None:
    ctx.draft = replace(BALANCED, source_document_ids=("U-1", " "))


@given("ett utkast med en rad som har både debet och kredit")
def _(ctx: Ctx) -> None:
    both = VoucherRow(OFFICE, debit=Money(10000), credit=Money(4000))
    ctx.draft = draft_with(both, credit(6000))


@when("kärnan validerar utkastet")
def _(ctx: Ctx) -> None:
    ctx.result = validate_voucher(ctx.draft)


@then("godkänns verifikationen")
def _(ctx: Ctx) -> None:
    assert isinstance(ctx.result, Voucher)
    assert ctx.result.rows == ctx.draft.rows
    assert ctx.result.description == ctx.draft.description
    assert ctx.result.event_date == ctx.draft.event_date
    assert ctx.result.counterparty == ctx.draft.counterparty
    assert ctx.result.counterparty_omitted_reason == ctx.draft.counterparty_omitted_reason
    assert ctx.result.source_document_ids == ctx.draft.source_document_ids == (ctx.source_id,)


@then(parsers.parse('underkänns det med felet "{code}" och meddelandet "{message}"'))
def _(ctx: Ctx, code: str, message: str) -> None:
    assert not isinstance(ctx.result, Voucher)
    assert [(e.code, e.message) for e in ctx.result] == [(code, message)]


@then(parsers.re(r'underkänns det med felet "(?P<code>[A-Z_]+)"$'))
def _(ctx: Ctx, code: str) -> None:
    assert not isinstance(ctx.result, Voucher)
    assert [e.code for e in ctx.result] == [code]
    assert all(e.message for e in ctx.result)


# --- Invariants ---

amounts = st.lists(st.integers(min_value=1, max_value=10**11), min_size=1, max_size=8)


@st.composite
def balanced_drafts(draw: st.DrawFn) -> VoucherDraft:
    """The same total, split independently into debit rows and credit rows."""
    debits = draw(amounts)
    total = sum(debits)
    cuts = draw(st.sets(st.integers(min_value=1, max_value=total), max_size=7)) - {total}
    edges = [0, *sorted(cuts), total]
    credits = [high - low for low, high in pairwise(edges)]
    accounts = st.integers(min_value=1000, max_value=8999).map(AccountNumber)
    rows = [debit(ore, draw(accounts)) for ore in debits]
    rows += [credit(ore, draw(accounts)) for ore in credits]
    return draft_with(*draw(st.permutations(rows)))


@for_all(balanced_drafts())
def test_every_balanced_draft_becomes_a_voucher_with_equal_sides(draft: VoucherDraft) -> None:
    voucher = validate_voucher(draft)
    assert isinstance(voucher, Voucher)
    debits = sum((row.debit for row in voucher.rows), ZERO)
    credits = sum((row.credit for row in voucher.rows), ZERO)
    assert debits == credits


@for_all(balanced_drafts(), st.integers(min_value=-(10**9), max_value=10**9))
def test_every_imbalance_is_reported_with_its_difference(draft: VoucherDraft, off: int) -> None:
    assume(off != 0)
    extra = debit(off) if off > 0 else credit(-off)
    [error] = errors_of(replace(draft, rows=(*draft.rows, extra)))
    assert error.code == "UNBALANCED"
    assert error.difference == Money(off)
    assert error.message == f"obalans {Money(abs(off))} kr"


# --- Error codes from the spec without a scenario ---


def test_a_draft_without_rows_is_rejected() -> None:
    assert codes_of(draft_with()) == ["EMPTY"]


def test_a_draft_with_one_row_is_rejected() -> None:
    assert "ONE_ROW" in codes_of(draft_with(debit(100)))


def test_a_negative_amount_is_rejected() -> None:
    assert codes_of(draft_with(debit(-100), credit(-100))) == ["NEGATIVE_AMOUNT"] * 2


def test_blank_text_does_not_count_as_a_description() -> None:
    assert codes_of(replace(BALANCED, description="  ")) == ["MISSING_DESCRIPTION"]


def test_blank_text_does_not_count_as_a_counterparty_or_a_reason() -> None:
    draft = replace(BALANCED, counterparty=" ", counterparty_omitted_reason=" ")
    assert codes_of(draft) == ["MISSING_COUNTERPARTY"]


def test_all_errors_are_reported_at_once() -> None:
    draft = replace(draft_with(debit(100), credit(50)), description="", source_document_ids=())
    assert set(codes_of(draft)) == {"UNBALANCED", "MISSING_DESCRIPTION", "MISSING_SOURCE"}


# --- A voucher is always valid ---


def test_an_invalid_voucher_cannot_be_constructed() -> None:
    with pytest.raises(ValueError):
        Voucher(
            event_date=date(2026, 3, 14),
            booking_date=date(2026, 3, 14),
            description="Kontorsmaterial",
            counterparty="Pappershandeln AB",
            source_document_ids=("U-1",),
            rows=(debit(100), credit(50)),
        )


def test_a_voucher_is_immutable() -> None:
    voucher = validate_voucher(BALANCED)
    assert isinstance(voucher, Voucher)
    with pytest.raises(FrozenInstanceError):
        voucher.description = "Annat"  # type: ignore[misc]
