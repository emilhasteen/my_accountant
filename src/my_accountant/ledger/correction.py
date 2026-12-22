"""Corrections as new vouchers that point to the original."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING

from my_accountant.ledger.voucher import Voucher, VoucherRow

if TYPE_CHECKING:
    from my_accountant.ledger.journal import JournalEntry


class CorrectionKind(StrEnum):
    REVERSAL = "REVERSAL"
    REPLACEMENT = "REPLACEMENT"


@dataclass(frozen=True, slots=True)
class CorrectionDetails:
    """Why, by whom and when. ``corrected_by`` comes from the session, never from an LLM."""

    reason: str
    corrected_by: str
    corrected_on: date
    booking_date: date

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError("orsak till rättelsen saknas")
        _require_who(self.corrected_by)


@dataclass(frozen=True, kw_only=True)
class CorrectionVoucher(Voucher):
    """BFL 5 kap. 5 §: a correction states when it was made and by whom."""

    corrects: str
    kind: CorrectionKind
    corrected_by: str
    corrected_on: date

    def __post_init__(self) -> None:
        super().__post_init__()
        _require_who(self.corrected_by)


def reverse(original: JournalEntry, details: CorrectionDetails) -> CorrectionVoucher:
    """Cancel the original by swapping debit and credit on every row."""
    rows = tuple(replace(r, debit=r.credit, credit=r.debit) for r in original.voucher.rows)
    return _correction(original, rows, details, CorrectionKind.REVERSAL)


def correct(
    original: JournalEntry, new_rows: tuple[VoucherRow, ...], details: CorrectionDetails
) -> tuple[CorrectionVoucher, CorrectionVoucher]:
    """Return a reversal and its replacement. Append both, in that order."""
    replacement = _correction(original, new_rows, details, CorrectionKind.REPLACEMENT)
    return reverse(original, details), replacement


def _correction(
    original: JournalEntry,
    rows: tuple[VoucherRow, ...],
    details: CorrectionDetails,
    kind: CorrectionKind,
) -> CorrectionVoucher:
    voucher = original.voucher
    return CorrectionVoucher(
        event_date=voucher.event_date,
        booking_date=details.booking_date,
        description=f"Rättelse av {original.id}: {details.reason}",
        counterparty=voucher.counterparty,
        counterparty_omitted_reason=voucher.counterparty_omitted_reason,
        source_document_ids=voucher.source_document_ids,
        rows=rows,
        corrects=original.id,
        kind=kind,
        corrected_by=details.corrected_by,
        corrected_on=details.corrected_on,
    )


def _require_who(corrected_by: str) -> None:
    if not corrected_by.strip():
        raise ValueError("det saknas vem som gjorde rättelsen")
