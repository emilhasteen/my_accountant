"""Postings in the database. The copy and the queue store them the same way."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, RowMapping, text

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import VoucherRow


def insert_rows(conn: Connection, table: str, rows: Mapping[UUID, Iterable[VoucherRow]]) -> None:
    """Add the postings of each voucher, in order."""
    values = [
        {
            "voucher_id": voucher_id,
            "position": position,
            "account": row.account.value,
            "debit": row.debit.ore,
            "credit": row.credit.ore,
            "text": row.text,
        }
        for voucher_id, voucher_rows in rows.items()
        for position, row in enumerate(voucher_rows)
    ]
    if values:
        conn.execute(
            text(
                f"INSERT INTO {table} (voucher_id, position, account, debit_ore, credit_ore, text)"
                " VALUES (:voucher_id, :position, :account, :debit, :credit, :text)"
            ),
            values,
        )


def load_rows(
    conn: Connection, table: str, voucher_ids: Iterable[UUID]
) -> dict[UUID, tuple[VoucherRow, ...]]:
    """The postings of the given vouchers, in order."""
    found: defaultdict[UUID, list[VoucherRow]] = defaultdict(list)
    query = text(
        f"SELECT * FROM {table} WHERE voucher_id = ANY(:ids) ORDER BY voucher_id, position"
    )
    for row in query_all(conn, query, ids=list(voucher_ids)):
        found[row["voucher_id"]].append(
            VoucherRow(
                AccountNumber(row["account"]),
                Money(row["debit_ore"]),
                Money(row["credit_ore"]),
                row["text"],
            )
        )
    return {voucher_id: tuple(rows) for voucher_id, rows in found.items()}


def query_all(conn: Connection, query: Any, **params: object) -> list[RowMapping]:
    return list(conn.execute(query, params).mappings())
