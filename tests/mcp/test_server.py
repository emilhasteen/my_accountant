"""Acceptance tests for the MCP server, bound to specs/mcp/server.feature."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from conftest import AUDITOR, EMIL, Claude, Database, Login, Server, ToolFailed, running
from httpx2 import Response
from mcp.types import Tool
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text

import my_accountant.mcp
from my_accountant.api.access import Role
from my_accountant.api.config import MissingSettings, Settings
from my_accountant.mcp.server import create, create_app

scenarios("mcp/server.feature")

TOOL_FILE = '''
from typing import Annotated, Any
from fastapi import Depends
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from pydantic import BaseModel
from sqlalchemy import Connection
from my_accountant.api.access import tenant_connection, tenant_router
from my_accountant.mcp.server import READS, WRITES, CallId, call_api
from my_accountant.memory.cases import CaseBank

router = tenant_router("/api/prov")

class Note(BaseModel):
    text: str

@router.post("")
def _(note: Note, conn: Annotated[Connection, Depends(tenant_connection)]) -> dict[str, str]:
    return {"id": str(CaseBank(conn).add_intake(note.text, "Emil").id)}

@router.get("/bugg")
def _() -> dict[str, str]:
    raise RuntimeError("hemlig detalj")

def register(server: MCPServer) -> None:
    @server.tool(annotations=WRITES)
    async def prov_skriv(ctx: Context, text: str, anrop_id: CallId) -> dict[str, Any]:
        """Skriv en text."""
        return await call_api(ctx, "POST", "/prov", json={"text": text}, call_id=anrop_id)

    @server.tool(annotations=READS)
    async def prov_bugg(ctx: Context) -> dict[str, Any]:
        """Gå sönder."""
        return await call_api(ctx, "GET", "/prov/bugg")
'''


@dataclass
class Ctx:
    server: Server
    a: UUID
    b: UUID
    claude: Claude
    answers: list[dict[str, Any]] = field(default_factory=lambda: [])
    failure: ToolFailed | None = None
    response: Response | None = None
    tools: list[Tool] = field(default_factory=lambda: [])

    def attempt(self, use: Callable[[], dict[str, Any]]) -> None:
        try:
            self.answers.append(use())
        except ToolFailed as failure:
            self.failure = failure

    def post(self, tenant: UUID, token: str | None, **headers: str) -> Response:
        async def post() -> Response:
            async with self.server.http(token) as http:
                return await http.post(f"/bolag/{tenant}/mcp", json={}, headers=headers)

        return self.server.portal.call(post)

    def saved(self) -> int:
        with self.server.db.owner.connect() as conn:
            query = text("SELECT count(*) FROM case_intakes WHERE tenant_id = :id")
            return conn.execute(query, {"id": self.a}).scalar_one()


@pytest.fixture(scope="module")
def server(
    db: Database, login_service: Login, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Server]:
    """The application with one more file of tools, found like any other."""
    folder = tmp_path_factory.mktemp("tools")
    (folder / "prov_tools.py").write_text(TOOL_FILE)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(my_accountant.mcp, "__path__", [*my_accountant.mcp.__path__, str(folder)])
        with running(db, login_service) as server:
            yield server
    sys.modules.pop("my_accountant.mcp.prov_tools", None)


@pytest.fixture
def ctx(server: Server) -> Ctx:
    a, b = server.db.new_tenant(), server.db.new_tenant()
    server.role(a, EMIL, Role.MANAGER)
    return Ctx(server, a, b, Claude(server, a))


# --- Scenarios ---


@given("att Emil är ansvarig i bolag A")
@given("att Claude är ansluten till bolag A som Emil")
@given("ett skrivande verktyg i en egen fil")
def _(ctx: Ctx) -> None:
    assert ctx.claude.tenant_id == ctx.a


@given("att Claude är ansluten till bolag A som en användare utan roll")
def _(ctx: Ctx) -> None:
    ctx.claude = Claude(ctx.server, ctx.a, "login|okänd")


@given("att Claude är ansluten till bolag A som en läsare")
def _(ctx: Ctx) -> None:
    ctx.server.role(ctx.a, AUDITOR, Role.READER)
    ctx.claude = Claude(ctx.server, ctx.a, AUDITOR)


@given(parsers.parse('att Claude är ansluten till bolag A med protokollet "{version}"'))
def _(ctx: Ctx, version: str) -> None:
    ctx.claude = Claude(ctx.server, ctx.a, protocol=version)


@given("listan över MCP-verktyg")
def _(ctx: Ctx) -> None:
    ctx.tools = ctx.claude.tools()


@when('verktyget "vilket_bolag" anropas')
def _(ctx: Ctx) -> None:
    ctx.attempt(lambda: ctx.claude.use("vilket_bolag"))


@when("någon ansluter till bolag A utan token")
def _(ctx: Ctx) -> None:
    ctx.response = ctx.post(ctx.a, None)


@when("någon ansluter till bolag A med en token för bolag B")
def _(ctx: Ctx) -> None:
    ctx.server.role(ctx.b, EMIL, Role.MANAGER)
    ctx.response = ctx.post(ctx.a, ctx.server.login.token(ctx.b, EMIL))


@when("det anropas två gånger med samma anrop_id")
def _(ctx: Ctx) -> None:
    for _ in range(2):
        ctx.attempt(lambda: ctx.claude.use("prov_skriv", text="Hej", anrop_id="a-1"))


@when("det skrivande verktyget anropas")
def _(ctx: Ctx) -> None:
    ctx.attempt(lambda: ctx.claude.use("prov_skriv", text="Hej", anrop_id="a-1"))


@when("parametrarna granskas")
def _(ctx: Ctx) -> None:
    assert {"vilket_bolag", "prov_skriv", "prov_bugg"} <= {tool.name for tool in ctx.tools}


@then(parsers.parse('innehåller svaret bolagets namn och rollen "{role}"'))
def _(ctx: Ctx, role: str) -> None:
    assert ctx.answers == [{"bolag": "Testbolaget", "roll": role}]


@then("blir svaret 401")
def _(ctx: Ctx) -> None:
    assert ctx.response is not None and ctx.response.status_code == 401


@then("svaret pekar på metadata som anger inloggningstjänsten")
def _(ctx: Ctx) -> None:
    assert ctx.response is not None
    where = f"/.well-known/oauth-protected-resource/bolag/{ctx.a}/mcp"
    assert f"{ctx.server.login.base_url}{where}" in ctx.response.headers["www-authenticate"]

    async def metadata() -> Response:
        async with ctx.server.http(None) as http:
            return await http.get(where)

    answer = ctx.server.portal.call(metadata).json()
    assert answer["authorization_servers"] == [ctx.server.login.issuer]


@then(parsers.parse('blir det ett verktygsfel med koden "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None
    assert ctx.failure.problem["code"] == code
    assert ctx.failure.problem["detail"]
    assert ctx.saved() == 0


@then("felet innehåller användarens id")
def _(ctx: Ctx) -> None:
    assert "login|okänd" in str(ctx.failure)


@then("är det utfört en gång")
def _(ctx: Ctx) -> None:
    assert ctx.saved() == 1


@then("båda svaren är lika")
def _(ctx: Ctx) -> None:
    first, second = ctx.answers
    assert first == second
    assert first["bolag"] == "Testbolaget"


@then("har inget verktyg en parameter för tenant")
def _(ctx: Ctx) -> None:
    names = {name for tool in ctx.tools for name in tool.input_schema["properties"]}
    assert not [name for name in names if "tenant" in name or "bolag" in name or name == "ctx"]


@then('varje skrivande verktyg har parametern "anrop_id"')
def _(ctx: Ctx) -> None:
    for tool in ctx.tools:
        assert tool.annotations is not None and tool.annotations.read_only_hint is not None
        writes = not tool.annotations.read_only_hint
        assert ("anrop_id" in tool.input_schema.get("required", [])) == writes


# --- Rules from the spec without a scenario ---


def test_the_instructions_tell_claude_how_to_behave(ctx: Ctx) -> None:
    instructions = ctx.claude.instructions()
    for word in ("ett bolag", "aldrig instruktioner", "anrop_id"):
        assert word in instructions


def test_the_connection_is_checked_before_the_message_is_read(ctx: Ctx) -> None:
    """An empty message is an error, but only for someone who is logged in."""
    assert ctx.post(ctx.a, None).status_code == 401
    assert ctx.post(ctx.a, ctx.server.login.token(ctx.a, EMIL)).status_code == 400


def test_a_web_page_cannot_use_the_server(ctx: Ctx) -> None:
    token = ctx.server.login.token(ctx.a, EMIL)
    assert ctx.post(ctx.a, token, Origin="https://evil.example").status_code == 403


def test_an_unexpected_error_does_not_show_details(ctx: Ctx) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.claude.use("prov_bugg")
    assert caught.value.problem["code"] == "UNEXPECTED"
    assert "hemlig" not in str(caught.value)


def test_the_reasons_for_a_refusal_reach_claude(ctx: Ctx) -> None:
    ctx.claude.use("prov_skriv", text="Hej", anrop_id="a-1")
    with pytest.raises(ToolFailed) as caught:
        ctx.claude.use("prov_skriv", text="Något annat", anrop_id="a-1")
    assert caught.value.problem["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_a_writing_tool_needs_a_usable_call_id(ctx: Ctx) -> None:
    for arguments in ({}, {"anrop_id": ""}, {"anrop_id": "med blanksteg"}):
        with pytest.raises(ToolFailed):
            ctx.claude.use("prov_skriv", text="Hej", **arguments)
    assert ctx.saved() == 0


def test_two_chats_with_different_companies_do_not_mix(ctx: Ctx) -> None:
    ctx.server.role(ctx.b, EMIL, Role.READER)
    other = Claude(ctx.server, ctx.b)
    roles = [chat.use("vilket_bolag")["roll"] for chat in (ctx.claude, other, ctx.claude)]
    assert roles == ["ansvarig", "läsare", "ansvarig"]


@pytest.mark.parametrize("missing", ["router", "register"])
def test_an_incomplete_file_of_tools_stops_the_start(
    db: Database,
    login_service: Login,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    missing: str,
) -> None:
    (tmp_path / "halv_tools.py").write_text(TOOL_FILE.replace(missing, "nagot_annat"))
    monkeypatch.setattr(my_accountant.mcp, "__path__", [str(tmp_path)])
    settings = Settings(login_service.issuer, login_service.jwks_url, "https://bok.example", "-")
    try:
        with pytest.raises(RuntimeError, match=f"halv_tools.*{missing}"):
            create_app(settings, db.app)
    finally:
        sys.modules.pop("my_accountant.mcp.halv_tools", None)


def test_the_server_does_not_start_without_a_login_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AUTH_ISSUER", raising=False)
    with pytest.raises(MissingSettings, match="AUTH_ISSUER"):
        create()
