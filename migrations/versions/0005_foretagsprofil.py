"""Company profiles. A version is never changed or deleted, a proposal never deleted."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from my_accountant.db.tables import tenant_table

revision = "0005"
down_revision = "0004"

ADD = "SELECT, INSERT"


def upgrade() -> None:
    tenant_table(
        "profile_proposals",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("based_on", sa.Integer, nullable=False),
        sa.Column("changes", JSONB, nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("proposed_by", sa.Text, nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved", sa.Boolean),
        sa.Column("decided_by", sa.Text),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("tenant_id", "id"),
        sa.CheckConstraint("num_nulls(approved, decided_by, decided_at) IN (0, 3)"),
        app=f"{ADD}, UPDATE (approved, decided_by, decided_at)",
    )
    tenant_table(
        "company_profiles",
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("proposal_id", sa.Uuid, nullable=False),
        sa.Column("fields", JSONB, nullable=False),
        sa.Column("approved_by", sa.Text, nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "version"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "proposal_id"], ["profile_proposals.tenant_id", "profile_proposals.id"]
        ),
        app=ADD,
    )
