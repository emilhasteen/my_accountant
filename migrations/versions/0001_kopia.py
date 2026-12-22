"""The copy of Fortnox and the queue to it (ADR 0009).

There is no downgrade: the queue holds approvals that exist nowhere else.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

from my_accountant.db.tables import protect, tenant_table

revision = "0001"
down_revision = None

READ = "SELECT"
ADD = "SELECT, INSERT"
CHANGE = "SELECT, INSERT, UPDATE"

VOUCHER_NUMBER = ("tenant_id", "year_start", "series", "number")


def upgrade() -> None:
    for role in ("app", "sync"):
        op.execute(
            f"DO $$ BEGIN CREATE ROLE {role} NOLOGIN; "
            "EXCEPTION WHEN duplicate_object THEN NULL; END $$"
        )

    op.execute(
        "DO $$ BEGIN IF EXISTS (SELECT FROM pg_roles WHERE rolname IN ('app', 'sync')"
        " AND (rolsuper OR rolbypassrls)) THEN"
        " RAISE EXCEPTION 'app and sync must not bypass row level security'; END IF; END $$"
    )

    op.create_table(
        "tenants",
        sa.Column("tenant_id", sa.Uuid, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
    )
    protect("tenants", app=READ, sync=READ)

    # The copy. Only the sync role writes here, and a voucher is never updated:
    # a change in Fortnox becomes a new version.
    tenant_table(
        "ledger_state",
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_through", sa.Date),
        sa.PrimaryKeyConstraint("tenant_id"),
        app=READ,
        sync=CHANGE,
    )
    tenant_table(
        "financial_years",
        sa.Column("start_date", sa.Date, nullable=False),
        sa.Column("end_date", sa.Date, nullable=False),
        sa.Column("company_form", sa.Text, nullable=False),
        sa.Column("deviation", sa.Text),
        sa.Column("in_fortnox", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.PrimaryKeyConstraint("tenant_id", "start_date"),
        app=READ,
        sync=CHANGE,
    )
    tenant_table(
        "vouchers",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("year_start", sa.Date, nullable=False),
        sa.Column("series", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("booking_date", sa.Date, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("removed", sa.Boolean, nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint(*VOUCHER_NUMBER, "version"),
        _year_key(),
        app=READ,
        sync=ADD,
    )
    tenant_table("voucher_rows", *_row_columns("vouchers"), app=READ, sync=ADD)
    op.execute(
        "CREATE VIEW current_vouchers WITH (security_invoker = true) AS"
        " SELECT * FROM (SELECT DISTINCT ON (tenant_id, year_start, series, number) *"
        " FROM vouchers ORDER BY tenant_id, year_start, series, number, version DESC) latest"
        " WHERE NOT removed"
    )
    op.execute("GRANT SELECT ON current_vouchers TO app, sync")

    # The queue. Rows are only added, so who approved what stays on record
    # (BFL 5 kap. 11 §).
    tenant_table(
        "outbox",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("position", sa.BigInteger, sa.Identity(always=True), nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_by", sa.Text, nullable=False),
        sa.Column("year_start", sa.Date, nullable=False),
        sa.Column("event_date", sa.Date, nullable=False),
        sa.Column("booking_date", sa.Date, nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("counterparty", sa.Text),
        sa.Column("counterparty_omitted_reason", sa.Text),
        sa.Column("source_document_ids", ARRAY(sa.Text), nullable=False),
        sa.Column("corrects", sa.Text),
        sa.Column("kind", sa.Text),
        sa.Column("corrected_by", sa.Text),
        sa.Column("corrected_on", sa.Date),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.UniqueConstraint("tenant_id", "id", "year_start"),
        _year_key(),
        app=ADD,
        sync=READ,
    )
    tenant_table("outbox_rows", *_row_columns("outbox"), app=ADD, sync=READ)
    tenant_table(
        "outbox_receipts",
        sa.Column("outbox_id", sa.Uuid, nullable=False),
        sa.Column("year_start", sa.Date, nullable=False),
        sa.Column("series", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "outbox_id"),
        sa.UniqueConstraint(*VOUCHER_NUMBER),
        sa.ForeignKeyConstraint(
            ["tenant_id", "outbox_id", "year_start"],
            ["outbox.tenant_id", "outbox.id", "outbox.year_start"],
        ),
        app=ADD,
        sync=READ,
    )


def _year_key() -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["tenant_id", "year_start"], ["financial_years.tenant_id", "financial_years.start_date"]
    )


def _row_columns(parent: str) -> list[sa.schema.SchemaItem]:
    """Postings of a voucher, in the copy and in the queue. Amounts are in öre."""
    return [
        sa.Column("voucher_id", sa.Uuid, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("account", sa.Integer, nullable=False),
        sa.Column("debit_ore", sa.BigInteger, nullable=False),
        sa.Column("credit_ore", sa.BigInteger, nullable=False),
        sa.Column("text", sa.Text),
        sa.PrimaryKeyConstraint("tenant_id", "voucher_id", "position"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "voucher_id"], [f"{parent}.tenant_id", f"{parent}.id"]
        ),
    ]
