"""Approved vouchers on their way to Fortnox. Nothing here is booked yet (ADR 0009)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping, text
from sqlalchemy.exc import IntegrityError

from my_accountant.db.copy import LedgerCopy
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.rows import insert_rows, load_rows, query_all
from my_accountant.ledger.correction import CorrectionKind, CorrectionVoucher
from my_accountant.ledger.periods import (
    AccountingPeriods,
    FinancialYear,
    PeriodError,
    PeriodErrorCode,
)
from my_accountant.ledger.voucher import Voucher, VoucherRow

_DAY = timedelta(days=1)


class NotBookable(ValueError):
    """The booking date is locked in Fortnox or outside the financial years."""

    def __init__(self, error: PeriodError) -> None:
        super().__init__(error.message)
        self.error = error


@dataclass(frozen=True, slots=True)
class OutboxEntry:
    id: UUID
    voucher: Voucher
    approved_by: str
    queued_at: datetime
    number: VoucherNumber | None = None
    """Set once Fortnox has received the voucher."""


class Outbox:
    """The queue for the tenant of the given transaction."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def queue(self, voucher: Voucher, approved_by: str) -> OutboxEntry:
        """Queue an approved voucher, or raise ``NotBookable``."""
        if not approved_by.strip():
            raise ValueError("det saknas vem som godkände verifikationen")
        copy = LedgerCopy(self._conn)
        years = copy.financial_years()
        error = _period_error(voucher, years, copy.locked_through())
        if error is not None:
            raise NotBookable(error)
        entry = OutboxEntry(uuid4(), voucher, approved_by, datetime.now(UTC))
        self._insert(entry)
        return entry

    def confirm(self, entry_id: UUID, number: VoucherNumber) -> None:
        """Record the number Fortnox gave a queued voucher. This can only be done once."""
        params = {"id": entry_id, "series": number.series, "number": number.number}
        taken = text(
            "SELECT 1 FROM outbox o JOIN financial_years y"
            " ON y.in_fortnox AND o.booking_date BETWEEN y.start_date AND y.end_date"
            " JOIN outbox other ON other.booking_date BETWEEN y.start_date AND y.end_date"
            " JOIN outbox_receipts r ON r.outbox_id = other.id"
            " WHERE o.id = :id AND r.series = :series AND r.number = :number"
            # The number is free again if the other voucher was removed in Fortnox.
            " AND (EXISTS (SELECT FROM current_vouchers v WHERE v.year_start = y.start_date"
            " AND v.series = r.series AND v.number = r.number)"
            " OR NOT EXISTS (SELECT FROM vouchers v WHERE v.removed AND v.series = r.series"
            " AND v.number = r.number AND v.position > r.removed_through))"
        )
        if self._conn.execute(taken, params).first():
            raise ValueError(f"{number} tillhör redan en verifikation i kön samma räkenskapsår")
        receipt = text(
            "INSERT INTO outbox_receipts"
            " (outbox_id, series, number, confirmed_at, removed_through)"
            " SELECT id, :series, :number, now(), coalesce((SELECT max(v.position)"
            " FROM vouchers v WHERE v.removed AND v.series = :series AND v.number = :number), 0)"
            " FROM outbox WHERE id = :id"
        )
        try:
            with self._conn.begin_nested():
                added = self._conn.execute(receipt, params).rowcount
        except IntegrityError as err:
            raise ValueError(f"{entry_id} har redan ett nummer") from err
        if not added:
            raise ValueError(f"{entry_id} finns inte i kön")

    def pending(self) -> Sequence[OutboxEntry]:
        """What is queued and has not yet been fetched back from Fortnox, oldest first.

        The financial year is looked up from the booking date every time, since the
        years can change in Fortnox while a voucher is on its way.
        """
        query = text(
            "SELECT o.*, r.series, r.number FROM outbox o"
            " LEFT JOIN outbox_receipts r ON r.outbox_id = o.id"
            " WHERE NOT EXISTS (SELECT FROM vouchers v JOIN financial_years y"
            " ON y.start_date = v.year_start"
            " WHERE NOT v.removed AND v.series = r.series AND v.number = r.number"
            " AND v.position > r.removed_through"
            " AND o.booking_date BETWEEN y.start_date AND y.end_date)"
            " ORDER BY o.position"
        )
        found = query_all(self._conn, query)
        rows = load_rows(self._conn, "outbox_rows", [row["id"] for row in found])
        return tuple(_entry(row, rows[row["id"]]) for row in found)

    def _insert(self, entry: OutboxEntry) -> None:
        voucher = entry.voucher
        correction = voucher if isinstance(voucher, CorrectionVoucher) else None
        values: dict[str, Any] = {
            "id": entry.id,
            "queued_at": entry.queued_at,
            "approved_by": entry.approved_by,
            "event_date": voucher.event_date,
            "booking_date": voucher.booking_date,
            "description": voucher.description,
            "counterparty": voucher.counterparty,
            "counterparty_omitted_reason": voucher.counterparty_omitted_reason,
            "source_document_ids": list(voucher.source_document_ids),
            "corrects": correction and correction.corrects,
            "kind": correction and correction.kind,
            "corrected_by": correction and correction.corrected_by,
            "corrected_on": correction and correction.corrected_on,
        }
        columns = ", ".join(values)
        placeholders = ", ".join(f":{name}" for name in values)
        self._conn.execute(text(f"INSERT INTO outbox ({columns}) VALUES ({placeholders})"), values)
        insert_rows(self._conn, "outbox_rows", {entry.id: voucher.rows})


def _entry(row: RowMapping, rows: tuple[VoucherRow, ...]) -> OutboxEntry:
    fields: dict[str, Any] = {
        "event_date": row["event_date"],
        "booking_date": row["booking_date"],
        "description": row["description"],
        "counterparty": row["counterparty"],
        "counterparty_omitted_reason": row["counterparty_omitted_reason"],
        "source_document_ids": tuple(row["source_document_ids"]),
        "rows": rows,
    }
    if row["corrects"] is None:
        voucher = Voucher(**fields)
    else:
        voucher = CorrectionVoucher(
            **fields,
            corrects=row["corrects"],
            kind=CorrectionKind(row["kind"]),
            corrected_by=row["corrected_by"],
            corrected_on=row["corrected_on"],
        )
    number = VoucherNumber(row["series"], row["number"]) if row["series"] else None
    return OutboxEntry(row["id"], voucher, row["approved_by"], row["queued_at"], number)


def _period_error(
    voucher: Voucher, years: Sequence[FinancialYear], locked_through: date | None
) -> PeriodError | None:
    """The core decides per month. Fortnox can also be locked through a day inside one."""
    periods = AccountingPeriods(years)
    if locked_through is None:
        return periods.check(voucher)
    for year in years:
        for period in year.periods():
            following = date(period.year + period.month // 12, period.month % 12 + 1, 1)
            if min(following - _DAY, year.end) <= locked_through:
                periods.lock(period)
    error = periods.check(voucher)
    first_open = locked_through + _DAY
    if error is not None:
        day = error.next_open_day
        if day is None or day > locked_through:
            return error
        return PeriodError(error.code, error.message, first_open)
    if voucher.booking_date > locked_through:
        return None
    message = f"Fortnox är låst till och med {locked_through}"
    return PeriodError(PeriodErrorCode.PERIOD_LOCKED, message, first_open)
