"""One transaction for one tenant."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Connection, Engine, text


@contextmanager
def tenant_session(engine: Engine, tenant_id: UUID) -> Generator[Connection]:
    """A transaction that only sees the tenant's rows. It is undone if the block raises.

    The tenant comes from the authenticated session, never from a value an LLM
    has filled in.
    """
    with engine.begin() as conn:
        # Local to the transaction, so a pooled connection never keeps the tenant.
        conn.execute(
            text("SELECT set_config('app.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_id)},
        )
        yield conn
