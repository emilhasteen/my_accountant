"""What a company reconciles, what was read in for it, and who approved it.

Nothing is changed or deleted: the last row about something is the one that applies.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

from my_accountant.db.tables import tenant_table

revision = "0010"
down_revision = "0009"


def _table(name: str, *items: sa.schema.SchemaItem) -> None:
    tenant_table(
        name,
        sa.Column("position", sa.BigInteger, sa.Identity(), nullable=False),
        *items,
        sa.Column("by", sa.Text, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "position"),
        app="SELECT, INSERT",
    )


def _account(*, nullable: bool = False) -> tuple[sa.Column[object], sa.ForeignKeyConstraint]:
    return (
        sa.Column("account_id", sa.Uuid, nullable=nullable),
        sa.ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["reconciliation_accounts.tenant_id", "reconciliation_accounts.id"],
        ),
    )


def upgrade() -> None:
    _table(
        "reconciliation_accounts",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("accounts", ARRAY(sa.Integer), nullable=False),
        sa.Column("interval", sa.Text, nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.UniqueConstraint("tenant_id", "id"),
    )
    _table(
        "reconciliation_account_ends",
        *_account(),
        sa.Column("last_day", sa.Date, nullable=False),
    )
    # A statement is either from the bank, for something to reconcile, or from the ledger,
    # for an account number.
    _table(
        "reconciliation_statements",
        *_account(nullable=True),
        sa.Column("ledger_account", sa.Integer),
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("opening_ore", sa.BigInteger, nullable=False),
        sa.Column("closing_ore", sa.BigInteger, nullable=False),
        sa.Column("rows", JSONB, nullable=False),
        sa.Column("file_name", sa.Text, nullable=False),
        sa.CheckConstraint("num_nonnulls(account_id, ledger_account) = 1"),
    )
    _table(
        "reconciliation_subledgers",
        *_account(),
        sa.Column("as_of", sa.Date, nullable=False),
        sa.Column("total_ore", sa.BigInteger, nullable=False),
        sa.Column("rows", JSONB, nullable=False),
        sa.Column("file_name", sa.Text, nullable=False),
    )
    _table(
        "reconciliation_groups",
        *_account(),
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("in_bank", JSONB, nullable=False),
        sa.Column("in_book", JSONB, nullable=False),
        sa.UniqueConstraint("tenant_id", "id"),
    )
    _table(
        "reconciliation_ungrouped",
        sa.Column("group_id", sa.Uuid, nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "group_id"],
            ["reconciliation_groups.tenant_id", "reconciliation_groups.id"],
        ),
    )
    _table(
        "reconciliation_explanations",
        *_account(),
        sa.Column("month", sa.Text, nullable=False),
        sa.Column("figures", sa.Text, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("case_number", sa.Integer),
        sa.ForeignKeyConstraint(["tenant_id", "case_number"], ["cases.tenant_id", "cases.number"]),
    )
    # The figures are saved in full, to show later what was approved.
    _table(
        "reconciliation_decisions",
        *_account(),
        sa.Column("month", sa.Text, nullable=False),
        sa.Column("approved", sa.Boolean, nullable=False),
        sa.Column("figures", sa.Text),
        sa.Column("result", JSONB),
        sa.CheckConstraint("num_nulls(figures, result) = CASE WHEN approved THEN 0 ELSE 2 END"),
    )
