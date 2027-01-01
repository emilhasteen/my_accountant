"""The company that a chat has chosen, as a key that every call carries (ADR 0021).

A key is only added, never changed or removed. A user can look up their own keys before the
company is known, as with ``members``, and nobody else's.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from my_accountant.db.tables import tenant_table

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    tenant_table(
        "company_keys",
        sa.Column("key", sa.Text, nullable=False, unique=True),
        sa.Column("issuer", sa.Text, nullable=False),
        sa.Column("subject", sa.Text, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "key"),
        app="SELECT, INSERT",
    )
    op.execute("""
        CREATE POLICY own_keys ON company_keys FOR SELECT TO app USING (
            issuer = nullif(current_setting('app.issuer', true), '')
            AND subject = nullif(current_setting('app.subject', true), '')
        )
    """)
