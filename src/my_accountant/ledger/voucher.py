"""Vouchers with double-entry rows. A Voucher that exists is always valid."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, fields
from datetime import date
from enum import StrEnum

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money

_ZERO = Money(0)


class VoucherErrorCode(StrEnum):
    UNBALANCED = "UNBALANCED"
    EMPTY = "EMPTY"
    ONE_ROW = "ONE_ROW"
    NEGATIVE_AMOUNT = "NEGATIVE_AMOUNT"
    ZERO_ROW = "ZERO_ROW"
    BOTH_DEBIT_AND_CREDIT = "BOTH_DEBIT_AND_CREDIT"
    MISSING_DESCRIPTION = "MISSING_DESCRIPTION"
    MISSING_COUNTERPARTY = "MISSING_COUNTERPARTY"
    MISSING_SOURCE = "MISSING_SOURCE"


@dataclass(frozen=True, slots=True)
class VoucherError:
    """Why a draft was rejected. ``message`` is in Swedish."""

    code: VoucherErrorCode
    message: str
    difference: Money | None = None
    """Debit minus credit, set for ``UNBALANCED``."""


@dataclass(frozen=True, slots=True)
class VoucherRow:
    """One posting. In a valid voucher exactly one of debit and credit is above zero."""

    account: AccountNumber
    debit: Money
    credit: Money
    text: str | None = None


@dataclass(frozen=True)
class _VoucherFields:
    event_date: date
    booking_date: date
    description: str
    counterparty: str | None
    source_document_ids: tuple[str, ...]
    rows: tuple[VoucherRow, ...]
    counterparty_omitted_reason: str | None = None


@dataclass(frozen=True)
class VoucherDraft(_VoucherFields):
    """What an agent proposes. It may be wrong in any way ``validate_voucher`` reports."""


@dataclass(frozen=True)
class Voucher(_VoucherFields):
    """A valid voucher. Use ``validate_voucher`` to get the errors as data."""

    def __post_init__(self) -> None:
        errors = list(_errors(self))
        if errors:
            raise ValueError("; ".join(error.message for error in errors))


def validate_voucher(draft: VoucherDraft) -> Voucher | list[VoucherError]:
    """Turn a draft into a voucher, or return everything that is wrong with it."""
    errors = list(_errors(draft))
    if errors:
        return errors
    return Voucher(**{f.name: getattr(draft, f.name) for f in fields(draft)})


def _errors(voucher: _VoucherFields) -> Iterator[VoucherError]:
    # BFL 5 kap. 7 §: a voucher states what the business event concerns, and with whom.
    if _is_blank(voucher.description):
        yield VoucherError(VoucherErrorCode.MISSING_DESCRIPTION, "beskrivning saknas")
    # BFL 5 kap. 8 §: the counterparty may be left out in some cases. Whether the
    # reason holds is for the person who approves the proposal to judge.
    if _is_blank(voucher.counterparty) and _is_blank(voucher.counterparty_omitted_reason):
        yield VoucherError(
            VoucherErrorCode.MISSING_COUNTERPARTY, "motpart saknas och inget skäl är angivet"
        )
    if not voucher.source_document_ids or any(map(_is_blank, voucher.source_document_ids)):
        yield VoucherError(VoucherErrorCode.MISSING_SOURCE, "underlag saknas")
    if not voucher.rows:
        yield VoucherError(VoucherErrorCode.EMPTY, "verifikationen har inga rader")
    elif len(voucher.rows) == 1:
        yield VoucherError(VoucherErrorCode.ONE_ROW, "verifikationen har bara en rad")
    for number, row in enumerate(voucher.rows, start=1):
        yield from _row_errors(number, row)
    difference = sum((row.debit - row.credit for row in voucher.rows), _ZERO)
    if difference != _ZERO:
        size = max(difference, -difference)
        yield VoucherError(VoucherErrorCode.UNBALANCED, f"obalans {size} kr", difference)


def _is_blank(text: str | None) -> bool:
    return text is None or not text.strip()


def _row_errors(number: int, row: VoucherRow) -> Iterator[VoucherError]:
    where = f"rad {number}, konto {row.account.value}"
    if row.debit < _ZERO or row.credit < _ZERO:
        yield VoucherError(VoucherErrorCode.NEGATIVE_AMOUNT, f"negativt belopp på {where}")
    elif row.debit > _ZERO and row.credit > _ZERO:
        yield VoucherError(
            VoucherErrorCode.BOTH_DEBIT_AND_CREDIT, f"både debet och kredit på {where}"
        )
    elif row.debit == row.credit:
        yield VoucherError(VoucherErrorCode.ZERO_ROW, f"belopp saknas på {where}")
