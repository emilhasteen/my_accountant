"""Roles in a company, and answers to requests that may be sent again."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from my_accountant.db.tables import tenant_table

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    # Only the owner of the database gives and takes roles.
    tenant_table(
        "members",
        sa.Column("issuer", sa.Text, nullable=False),
        sa.Column("subject", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "issuer", "subject"),
        sa.CheckConstraint("role IN ('MANAGER', 'READER')"),
        app="SELECT",
    )
    tenant_table(
        "idempotent_requests",
        sa.Column("issuer", sa.Text, nullable=False),
        sa.Column("subject", sa.Text, nullable=False),
        sa.Column("key", sa.Text, nullable=False),
        sa.Column("fingerprint", sa.Text, nullable=False),
        sa.Column("status", sa.Integer, nullable=False),
        sa.Column("headers", JSONB, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("tenant_id", "issuer", "subject", "key"),
        app="SELECT, INSERT",
    )
