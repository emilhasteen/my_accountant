"""The postings of a voucher as a table to show in the chat (ADR 0020)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import Voucher

_ZERO = Money(0)


@dataclass(frozen=True, slots=True)
class PostingTableRow:
    """One posting. The side that is not used is ``None``, not zero."""

    account: AccountNumber
    account_name: str | None
    """``None`` when the name is not known."""
    debit: Money | None
    credit: Money | None


@dataclass(frozen=True, slots=True)
class PostingTable:
    """What is shown before approval and with the SIE file, one table per voucher."""

    booking_date: date
    description: str
    rows: tuple[PostingTableRow, ...]
    total_debit: Money
    total_credit: Money


def posting_table(voucher: Voucher, account_names: Mapping[AccountNumber, str]) -> PostingTable:
    """Lay out a voucher with its rows in order. A missing account name is left empty."""
    return PostingTable(
        booking_date=voucher.booking_date,
        description=voucher.description,
        rows=tuple(
            PostingTableRow(
                account=row.account,
                account_name=account_names.get(row.account),
                debit=_used(row.debit),
                credit=_used(row.credit),
            )
            for row in voucher.rows
        ),
        total_debit=sum((row.debit for row in voucher.rows), _ZERO),
        total_credit=sum((row.credit for row in voucher.rows), _ZERO),
    )


def _used(amount: Money) -> Money | None:
    return None if amount == _ZERO else amount
