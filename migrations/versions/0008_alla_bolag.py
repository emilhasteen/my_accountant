"""A user can read their own roles in every company (ADR 0016).

Nothing else is shown without a tenant, and nothing at all unless both settings are made.
"""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.execute("""
        CREATE POLICY own_roles ON members FOR SELECT TO app USING (
            issuer = nullif(current_setting('app.issuer', true), '')
            AND subject = nullif(current_setting('app.subject', true), '')
        )
    """)
