"""Tests for the append-only journal."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.correction import CorrectionDetails, correct, reverse
from my_accountant.ledger.journal import Journal
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import Voucher, VoucherRow

ZERO = Money(0)
OFFICE = AccountNumber(6110)
BANK = AccountNumber(1930)
ROWS = (VoucherRow(OFFICE, Money(50000), ZERO), VoucherRow(BANK, ZERO, Money(50000)))
VOUCHER = Voucher(
    event_date=date(2026, 3, 14),
    booking_date=date(2026, 3, 14),
    description="Kontorsmaterial",
    counterparty="Pappershandeln AB",
    source_document_ids=("U-1",),
    rows=ROWS,
)
DETAILS = CorrectionDetails(
    reason="fel konto",
    corrected_by="Emil",
    corrected_on=date(2026, 4, 2),
    booking_date=date(2026, 4, 2),
)


def test_an_empty_journal_has_no_entries_and_no_balances() -> None:
    assert list(Journal()) == []
    assert Journal().balances() == {}


def test_entries_keep_registration_order_even_when_dates_do_not() -> None:
    journal = Journal()
    earlier = replace(VOUCHER, booking_date=date(2026, 1, 1))
    journal.append(VOUCHER)
    journal.append(earlier)
    assert [(e.id, e.voucher) for e in journal] == [("V1", VOUCHER), ("V2", earlier)]


def test_a_balance_is_debit_minus_credit() -> None:
    journal = Journal()
    journal.append(VOUCHER)
    journal.append(VOUCHER)
    assert journal.balances() == {OFFICE: Money(100000), BANK: Money(-100000)}


def test_changing_the_returned_balances_does_not_change_the_journal() -> None:
    journal = Journal()
    journal.append(VOUCHER)
    journal.balances().clear()
    assert journal.balances() == {OFFICE: Money(50000), BANK: Money(-50000)}


def test_corrections_are_found_from_the_original() -> None:
    journal = Journal()
    original = journal.append(VOUCHER)
    other = journal.append(VOUCHER)
    added = [journal.append(voucher) for voucher in correct(original, ROWS, DETAILS)]
    assert list(journal.corrections_of(original.id)) == added
    assert list(journal.corrections_of(other.id)) == []


def test_a_replacement_can_itself_be_corrected() -> None:
    journal = Journal()
    vouchers = correct(journal.append(VOUCHER), ROWS, DETAILS)
    replacement = [journal.append(voucher) for voucher in vouchers][-1]
    journal.append(reverse(replacement, DETAILS))
    assert set(journal.balances().values()) == {ZERO}


def test_a_voucher_cannot_be_replaced_twice() -> None:
    journal = Journal()
    reversal, replacement = correct(journal.append(VOUCHER), ROWS, DETAILS)
    journal.append(reversal)
    journal.append(replacement)
    before = list(journal)
    with pytest.raises(ValueError):
        journal.append(replacement)
    assert list(journal) == before


def test_a_correction_of_an_unknown_voucher_is_rejected() -> None:
    elsewhere = Journal().append(VOUCHER)
    journal = Journal()
    with pytest.raises(ValueError):
        journal.append(reverse(elsewhere, DETAILS))
    assert list(journal) == []
