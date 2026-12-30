"""Fetching the books from Fortnox from Claude, only when the user asks for it."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import Depends
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from sqlalchemy import Connection, Engine, create_engine

from my_accountant.api.access import (
    CONNECTIONS,
    Member,
    current_member,
    tenant_connection,
    tenant_router,
)
from my_accountant.api.config import sync_database_url
from my_accountant.fortnox import not_configured
from my_accountant.fortnox.connection import Fortnox, fortnox
from my_accountant.fortnox.fetch import fetch
from my_accountant.mcp.server import WRITES, CallId, call_api

_SWEDEN = ZoneInfo("Europe/Stockholm")


@lru_cache(maxsize=1)
def sync_engine() -> Engine:
    """The login that may change the copy. Nothing but the fetch uses it."""
    url = sync_database_url(os.environ)
    if not url:
        raise not_configured(("DATABASE_SYNC_URL",))
    # As in the API: error messages must not carry what is in the books to the log.
    return create_engine(url, pool_size=1, max_overflow=CONNECTIONS - 1, hide_parameters=True)


# --- Endpoint ---

router = tenant_router("/api/hamtning")


@router.post("")
def fetch_books(
    conn: Annotated[Connection, Depends(tenant_connection)],
    member: Annotated[Member, Depends(current_member)],
    fortnox: Annotated[Fortnox, Depends(fortnox)],
    sync: Annotated[Engine, Depends(sync_engine)],
) -> dict[str, Any]:
    done = fetch(conn, sync, fortnox, member.tenant_id)
    snapshot, changes = done.snapshot, done.changes
    return {
        "hamtat": snapshot.fetched_at.astimezone(_SWEDEN).isoformat(timespec="seconds"),
        "rakenskapsar": [year.end for year in snapshot.financial_years],
        "nya": len(changes.new),
        "andrade": len(changes.changed),
        "forsvunna": [
            {
                "nummer": str(voucher.number),
                "rakenskapsar": voucher.financial_year.end,
                "bokforingsdag": voucher.booking_date,
                "beskrivning": voucher.description,
            }
            for voucher in changes.gone
        ],
        "last_till_och_med": snapshot.locked_through,
    }


# --- Tool ---


def register(server: MCPServer) -> None:
    """Add the tool that fetches the books."""
    server.add_tool(fetch_tool, name="hamta_fran_fortnox", annotations=WRITES)


async def fetch_tool(ctx: Context, anrop_id: CallId) -> dict[str, Any]:
    """Hämta bolagets bokföring från Fortnox till appens kopia. Ändrar inget i Fortnox.

    Använd det bara när användaren har bett om det, aldrig på eget initiativ. Behövs färskare
    uppgifter än hamtat visar: säg det och låt användaren avgöra. Alla räkenskapsår hämtas, så
    det kan ta en stund.

    nya och andrade är antal verifikationer. forsvunna är de som inte längre finns i Fortnox:
    visa alltid dem. rakenskapsar är årens sista dagar. Misslyckas hämtningen är kopian
    oförändrad.
    """
    return await call_api(ctx, "POST", "/hamtning", call_id=anrop_id)
