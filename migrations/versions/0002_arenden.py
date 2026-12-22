"""The case bank. Cases are closed, never deleted (BFL 7 kap. 2 §)."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from my_accountant.db.tables import tenant_table

revision = "0002"
down_revision = "0001"

ADD = "SELECT, INSERT"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    tenant_table(
        "case_intakes",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("source_name", sa.Text),
        sa.Column("added_by", sa.Text, nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        app=ADD,
    )
    # ``state`` is what the events add up to, kept here so that it can be searched.
    tenant_table(
        "cases",
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("intake_id", sa.Uuid, nullable=False),
        sa.Column("state", JSONB, nullable=False),
        sa.Column("search_text", sa.Text, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "number"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "intake_id"], ["case_intakes.tenant_id", "case_intakes.id"]
        ),
        app=f"{ADD}, UPDATE (state, search_text, updated_at)",
    )
    tenant_table(
        "case_events",
        sa.Column("position", sa.BigInteger, sa.Identity(), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("by", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("note", sa.Text),
        sa.Column("changes", JSONB, nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "number", "position"),
        sa.ForeignKeyConstraint(["tenant_id", "number"], ["cases.tenant_id", "cases.number"]),
        app=ADD,
    )
