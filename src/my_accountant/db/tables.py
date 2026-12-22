"""How migrations create tables, so that no table lacks a tenant or a policy (ADR 0003)."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

CURRENT_TENANT = "nullif(current_setting('app.tenant_id', true), '')::uuid"


def tenant_table(
    name: str, *items: sa.schema.SchemaItem, app: str, sync: str | None = None
) -> None:
    """Create a table whose rows belong to a tenant and are only visible to it.

    ``tenant_id`` is filled in from the session. ``app`` and ``sync`` are what
    each role may do, for example ``"SELECT, INSERT"``. The primary key is up to
    the caller and should start with ``tenant_id``.
    """
    tenant_id = sa.Column(
        "tenant_id",
        sa.Uuid,
        sa.ForeignKey("tenants.tenant_id"),
        nullable=False,
        server_default=sa.text(CURRENT_TENANT),
    )
    op.create_table(name, tenant_id, *items)
    protect(name, app=app, sync=sync)


def protect(name: str, *, app: str, sync: str | None = None) -> None:
    """Show each tenant only its own rows, and give the roles their rights."""
    op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant ON {name} USING (tenant_id = {CURRENT_TENANT})")
    op.execute(f"GRANT {app} ON {name} TO app")
    if sync:
        op.execute(f"GRANT {sync} ON {name} TO sync")
