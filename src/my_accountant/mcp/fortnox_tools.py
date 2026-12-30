"""Connecting a company to Fortnox from Claude, and the page that Fortnox comes back to.

The endpoints below ``/api/fortnox`` do the work with ``ConnectionStore``. The page is the
only one without a login: it does nothing without a link that was just made in Claude.
"""

from __future__ import annotations

import logging
from html import escape
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from my_accountant.api.access import (
    Access,
    Member,
    current_member,
    tenant_connection,
    tenant_router,
)
from my_accountant.fortnox import FortnoxError, license_missing
from my_accountant.fortnox.connection import (
    ConnectionStore,
    Fortnox,
    LinkNotValid,
    Links,
    fortnox,
)
from my_accountant.mcp.server import READS, WRITES, CallId, call_api

_PAGE = "/fortnox/klar"
_LEFT_IN_FORTNOX = (
    "Appen läser inte längre bolaget. Integrationen finns kvar i Fortnox tills användaren tar"
    " bort den där."
)

Transaction = Annotated[Connection, Depends(tenant_connection)]
CurrentMember = Annotated[Member, Depends(current_member)]
TheFortnox = Annotated[Fortnox, Depends(fortnox)]


# --- Endpoints ---

router = tenant_router("/api/fortnox")


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approved: bool = Field(alias="godkand")


@router.get("")
def show(conn: Transaction, fortnox: TheFortnox) -> dict[str, Any]:
    return _shown(ConnectionStore(conn, fortnox))


@router.post("/lank")
def link(
    request: Request, conn: Transaction, member: CurrentMember, fortnox: TheFortnox
) -> dict[str, str]:
    return {"lank": _links(request, fortnox).create(conn, member.tenant_id, member.subject)}


@router.post("/bekraftelse")
def confirm(
    body: Decision, conn: Transaction, member: CurrentMember, fortnox: TheFortnox
) -> dict[str, Any]:
    store = ConnectionStore(conn, fortnox)
    if body.approved:
        store.confirm(member.subject)
    else:
        store.decline()
    return _shown(store)


@router.post("/borttagning")
def remove(conn: Transaction, fortnox: TheFortnox) -> dict[str, Any]:
    store = ConnectionStore(conn, fortnox)
    store.remove()
    return _shown(store) | {"i_fortnox": _LEFT_IN_FORTNOX}


def _links(request: Request, fortnox: Fortnox) -> Links:
    return Links(fortnox, f"{request.app.state.base_url}{_PAGE}")


def _shown(store: ConnectionStore) -> dict[str, Any]:
    status = store.status()
    connected, waiting = status.connected, status.waiting
    without = "väntar på bekräftelse" if waiting else "inte kopplad"
    return {
        "status": "kopplad" if connected else without,
        "kopplad": connected
        and {
            "namn": connected.name,
            "bekraftad": connected.confirmed_at,
            "av": connected.confirmed_by,
        },
        "vantar": waiting and {"namn": waiting.name, "organisationsnummer": waiting.number},
    }


# --- The page ---

page = APIRouter()


@page.get(_PAGE)
async def come_back(
    request: Request, fortnox: TheFortnox, state: str = "", code: str = "", error: str = ""
) -> HTMLResponse:
    """Where Fortnox sends the browser when the user has approved, or has not."""
    access: Access = request.app.state.access
    links = _links(request, fortnox)
    async with access.slots:
        return await run_in_threadpool(_finish, access, links, state, code, error)


def _finish(access: Access, links: Links, state: str, code: str, error: str) -> HTMLResponse:
    ask_again = "Gå tillbaka till Claude och be om en ny länk."
    try:
        tenant_id = links.use(access.engine, state)
        if "license" in error:
            raise license_missing()
        if error or not code:
            return _html(400, "Inget är kopplat", f"Fortnox gav inget godkännande. {ask_again}")
        name = links.approve(access.engine, tenant_id, code)
    except LinkNotValid:
        return _html(
            400, "Länken gäller inte", f"Den är för gammal eller redan använd. {ask_again}"
        )
    except FortnoxError as problem:
        detail = problem.detail[0].upper() + problem.detail[1:]
        return _html(400, "Inget är kopplat", f"{detail}. {ask_again}")
    return _html(
        200,
        "Nästan klart",
        f"{name} är godkänt i Fortnox. Gå tillbaka till Claude och bekräfta kopplingen.",
    )


def _html(status: int, title: str, message: str) -> HTMLResponse:
    # The address of the page holds a code, so it is neither saved nor passed on.
    headers = {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    }
    return HTMLResponse(
        '<!doctype html><html lang="sv"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width">'
        f"<title>{escape(title)}</title><h1>{escape(title)}</h1><p>{escape(message)}</p></html>",
        status,
        headers,
    )


class _HideCode(logging.Filter):
    """Keeps what Fortnox puts in the address of the page out of the log of requests."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                f"{_PAGE}?…" if isinstance(arg, str) and arg.startswith(f"{_PAGE}?") else arg
                for arg in record.args
            )
        return True


logging.getLogger("uvicorn.access").addFilter(_HideCode())


# --- Tools ---

_REMOVES = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
)


def register(server: MCPServer) -> None:
    """Add the tools for the connection to Fortnox."""
    server.add_tool(show_tool, name="visa_fortnoxkoppling", annotations=READS)
    server.add_tool(link_tool, name="koppla_fortnox", annotations=WRITES)
    server.add_tool(confirm_tool, name="bekrafta_fortnox", annotations=WRITES)
    server.add_tool(remove_tool, name="ta_bort_fortnoxkoppling", annotations=_REMOVES)


async def show_tool(ctx: Context) -> dict[str, Any]:
    """Om bolaget är kopplat till Fortnox, till vilket bolag där, sedan när och av vem.

    vantar är ett godkännande i Fortnox som ännu inte är bekräftat och inte används.
    """
    return await call_api(ctx, "GET", "/fortnox")


async def link_tool(ctx: Context, anrop_id: CallId) -> dict[str, Any]:
    """Börja koppla bolaget till Fortnox. Appen kan bara läsa där, aldrig ändra något.

    Använd det när användaren har bett om det. Visa lank ensam på en rad och säg att den
    gäller i 15 minuter och en gång. Användaren öppnar den, loggar in i Fortnox som
    systemadministratör, väljer det här bolaget och godkänner. När användaren är tillbaka:
    använd visa_fortnoxkoppling och sedan bekrafta_fortnox.
    """
    return await call_api(ctx, "POST", "/fortnox/lank", call_id=anrop_id)


async def confirm_tool(ctx: Context, godkand: bool, anrop_id: CallId) -> dict[str, Any]:
    """Bekräfta att rätt bolag godkändes i Fortnox, eller kasta godkännandet med false.

    Visa först namn och organisationsnummer under vantar i visa_fortnoxkoppling, och fråga om
    det är rätt bolag. Använd det här först när användaren har sagt ja. Saknas numret i bolagets
    uppgifter: säg att bara namnet går att jämföra. Skriv aldrig ut ett personnummer.
    """
    json = {"godkand": godkand}
    return await call_api(ctx, "POST", "/fortnox/bekraftelse", json=json, call_id=anrop_id)


async def remove_tool(ctx: Context, anrop_id: CallId) -> dict[str, Any]:
    """Ta bort bolagets koppling till Fortnox. Det som redan är hämtat finns kvar.

    Använd det bara när användaren har bett om det, och säg det som står i i_fortnox.
    """
    return await call_api(ctx, "POST", "/fortnox/borttagning", call_id=anrop_id)
