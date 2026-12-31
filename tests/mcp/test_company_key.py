"""Acceptance tests for the choice of company, bound to specs/mcp/bolagskod.feature.

Everything goes through the MCP server. What the spec leaves open is fixed here:

* ``valj_bolag`` takes the name in ``namn``, as ``skapa_bolag`` does. The spec says ``bolag``, but
  the tests of ``mcp/nytt-bolag-med-uppgifter`` rule out a parameter with that name.
* The API takes the key in the header ``Company-Key``, and refuses a login for all companies
  without it with ``COMPANY_KEY_MISSING``.
* The keys are in the table ``company_keys``, where ``expires_at`` says how long they last.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from conftest import Claude, Database, Server, ToolFailed, running
from httpx2 import Response
from mcp.types import Tool
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_all_companies import START, ClaudeForAll, Company, LoginForAll, approve, reconciles

from my_accountant.api import members
from my_accountant.api.access import Role
from my_accountant.mcp import calendar_tools

scenarios("mcp/bolagskod.feature")

BYGG = "Exempel Bygg AB"
KONSULT = "Exempel Konsult"
WITHOUT_KEY = {
    "visa_bolag",
    "valj_bolag",
    "visa_alla_kalendrar",
    "prova_nytt_bolag",
    "skapa_bolag",
}


@dataclass
class Ctx:
    server: Server
    emil: str
    auditor: str
    chats: list[ClaudeForAll] = field(default_factory=lambda: [])
    """Kept, since a chat makes its call ids from its own ``id``, which Python reuses."""
    companies: dict[str, UUID] = field(default_factory=lambda: {})
    keys: dict[str, str] = field(default_factory=lambda: {})
    """The key of each chat, by the name of its company."""
    answers: list[dict[str, Any]] = field(default_factory=lambda: [])
    failure: ToolFailed | None = None
    responses: list[Response] = field(default_factory=lambda: [])
    tools: list[Tool] = field(default_factory=lambda: [])
    before: list[str] = field(default_factory=lambda: [])

    def chat(self, subject: str = "") -> ClaudeForAll:
        chat = ClaudeForAll(self.server, UUID(int=0), subject or self.emil)
        self.chats.append(chat)
        return chat

    def company(self, name: str, role: Role | None = Role.MANAGER) -> UUID:
        tenant = self.server.db.new_tenant()
        with self.server.db.owner.begin() as conn:
            conn.execute(
                text("UPDATE tenants SET name = :name WHERE tenant_id = :id"),
                {"name": name, "id": tenant},
            )
        if role:
            self.server.role(tenant, self.emil, role)
        self.companies.setdefault(name, tenant)
        return tenant

    def own(self, name: str) -> Company:
        """The company through its own address, which knows nothing of keys."""
        tenant = self.companies[name]
        return Company(self.server, tenant, name, Claude(self.server, tenant, self.emil))

    def choose(self, name: str, subject: str = "") -> str:
        self.keys[name] = self.chat(subject).change("valj_bolag", namn=name)["bolagskod"]
        return self.keys[name]

    def attempt(self, use: Callable[[], dict[str, Any]]) -> None:
        try:
            self.answers.append(use())
        except ToolFailed as failure:
            self.failure = failure

    def refused(self, use: Callable[[], object]) -> dict[str, Any]:
        with pytest.raises(ToolFailed) as caught:
            use()
        return caught.value.problem

    def texts(self, name: str) -> int:
        with self.server.db.owner.connect() as conn:
            query = text("SELECT count(*) FROM case_intakes WHERE tenant_id = :id")
            return conn.execute(query, {"id": self.companies[name]}).scalar_one()

    def api(self, name: str, key: str | None, path: str = "mig") -> Response:
        login = self.server.login
        assert isinstance(login, LoginForAll)
        headers = {"Company-Key": key} if key else {}

        async def get() -> Response:
            async with self.server.http(login.token_for_all(self.emil)) as http:
                return await http.get(f"/bolag/{self.companies[name]}/api/{path}", headers=headers)

        return self.server.portal.call(get)


@pytest.fixture(scope="module")
def server(db: Database) -> Iterator[Server]:
    login = LoginForAll()
    with running(db, login) as server:
        yield server
    login.server.shutdown()


@pytest.fixture
def ctx(server: Server) -> Ctx:
    ctx = Ctx(server, f"login|{uuid4()}", f"login|{uuid4()}")
    ctx.company(BYGG)
    ctx.company(KONSULT)
    return ctx


# --- Scenarios ---


@given(parsers.parse('att Emil är ansvarig i "{one}" och "{other}"'))
def _(ctx: Ctx, one: str, other: str) -> None:
    assert list(ctx.companies) == [one, other]


@given("att Claude är ansluten till den gemensamma adressen som Emil")
def _(ctx: Ctx) -> None:
    assert ctx.chat().subject == ctx.emil


@given("ett ärende i vart och ett av bolagen")
def _(ctx: Ctx) -> None:
    for name in ctx.companies:
        chat = ctx.own(name).claude
        said = f"Kvitto saknas i {name}"
        text_id = chat.change("lagg_in_text", text=said)["text_id"]
        chat.change(
            "dela_upp", text_id=text_id, arenden=[{"titel": said, "kallstycken": [{"fran": said}]}]
        )


@given(parsers.parse('att "{name}" är valt'))
@given(parsers.parse('att en chatt har valt "{name}"'))
@given(parsers.parse('att en annan chatt sedan har valt "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.choose(name)


@given(parsers.parse('att Emil är ansvarig i ännu ett bolag som heter "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    assert ctx.company(name) != ctx.companies[name]


@given(parsers.parse('bolaget "{name}", där Emil inte har någon roll'))
def _(ctx: Ctx, name: str) -> None:
    ctx.company(name, role=None)


@given(parsers.parse('att Revisorn är läsare i "{name}" och har valt det'))
def _(ctx: Ctx, name: str) -> None:
    ctx.server.role(ctx.companies[name], ctx.auditor, Role.READER)
    ctx.choose(name, ctx.auditor)


@given(parsers.parse('att "{name}" valdes för 25 timmar sedan'))
def _(ctx: Ctx, name: str) -> None:
    ctx.choose(name)
    age(ctx, name, hours=25)


@given(parsers.parse('att Emils roll i "{name}" sedan har tagits bort'))
def _(ctx: Ctx, name: str) -> None:
    with ctx.server.db.owner.begin() as conn:
        assert members.remove(conn, ctx.companies[name], ctx.server.login.issuer, ctx.emil)


@given("listan över verktyg på den gemensamma adressen")
def _(ctx: Ctx) -> None:
    ctx.tools = ctx.chat().tools()


@when(parsers.re(r'bolaget "(?P<name>[^"]*)" väljs'))
def _(ctx: Ctx, name: str) -> None:
    ctx.attempt(lambda: ctx.chat().change("valj_bolag", namn=name))


@when(parsers.parse('bolaget "{name}" väljs två gånger med samma anrop_id'))
def _(ctx: Ctx, name: str) -> None:
    for _ in range(2):
        ctx.attempt(lambda: ctx.chat().use("valj_bolag", namn=name, anrop_id="a-1"))


@when("ärendena söks utan bolagskod")
def _(ctx: Ctx) -> None:
    ctx.attempt(lambda: ctx.chat().use("sok_arenden"))


@when("ärendena söks med koden")
def _(ctx: Ctx) -> None:
    ctx.attempt(lambda: ctx.chat().use("sok_arenden", bolagskod=ctx.keys[BYGG]))


@when(parsers.parse('ärendena söks med koden "{key}"'))
def _(ctx: Ctx, key: str) -> None:
    ctx.attempt(lambda: ctx.chat().use("sok_arenden", bolagskod=key))


@when("Emil söker ärendena med Revisorns kod")
def _(ctx: Ctx) -> None:
    ctx.attempt(lambda: ctx.chat(ctx.emil).use("sok_arenden", bolagskod=ctx.keys[BYGG]))


@when("den första chatten lägger in en text med sin kod")
@when("en text läggs in med koden")
def _(ctx: Ctx) -> None:
    ctx.attempt(lambda: ctx.chat().change("lagg_in_text", text="Hej", bolagskod=ctx.keys[BYGG]))


@when("Revisorn lägger in en text med koden")
def _(ctx: Ctx) -> None:
    chat = ctx.chat(ctx.auditor)
    ctx.attempt(lambda: chat.change("lagg_in_text", text="Hej", bolagskod=ctx.keys[BYGG]))


@when("alla kalendrar visas utan bolagskod")
def _(ctx: Ctx) -> None:
    ctx.attempt(lambda: ctx.chat().use("visa_alla_kalendrar"))


@when(parsers.parse('en rad i "{name}" klarmarkeras med koden'))
def _(ctx: Ctx, name: str) -> None:
    for each in (BYGG, name):
        ctx.own(each).onboard()
    [row, *_] = ctx.own(name).rows(fran=START, till="2028-12-31")
    ctx.before = statuses(ctx, name)
    ctx.attempt(
        lambda: ctx.chat().change(
            "klarmarkera", rader=[row["kod"]], klar=True, bolagskod=ctx.keys[BYGG]
        )
    )


@when("parametrarna granskas")
def _(ctx: Ctx) -> None:
    assert {tool.name for tool in ctx.tools} >= WITHOUT_KEY | {"klarmarkera", "vilket_bolag"}


@when(parsers.parse('API:t för "{name}" anropas med den gemensamma inloggningen'))
def _(ctx: Ctx, name: str) -> None:
    ctx.responses = [ctx.api(name, None), ctx.api(name, ctx.keys[KONSULT])]


@then(
    parsers.parse('innehåller svaret namnet "{name}", rollen "{role}" och en bolagskod'),
)
def _(ctx: Ctx, name: str, role: str) -> None:
    [answer] = ctx.answers
    assert (answer["bolag"], answer["roll"]) == (name, role)
    left = datetime.fromisoformat(answer["giltig_till"]) - datetime.now(UTC)
    assert timedelta(hours=23, minutes=55) < left <= timedelta(hours=24)


@then(parsers.parse('bolagskoden innehåller "{start}"'))
def _(ctx: Ctx, start: str) -> None:
    assert re.fullmatch(rf"{start}[a-z0-9-]*-[a-z0-9]{{8,}}", ctx.answers[0]["bolagskod"])


@then("nekas anropet")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None and "bolagskod" in str(ctx.failure)


@then(parsers.parse('visas bara ärendet i "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    [found] = ctx.answers[0]["traffar"]
    assert found["titel"] == f"Kvitto saknas i {name}"


@then(parsers.parse('svaret anger bolaget "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    assert ctx.answers[0]["bolag"] == name


@then(parsers.parse('finns texten bara i "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    assert {each: ctx.texts(each) for each in ctx.companies} == {
        each: int(each == name) for each in ctx.companies
    }


@then(parsers.parse('blir det ett verktygsfel med koden "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None and not ctx.answers
    assert ctx.failure.problem["code"] == code


@then("felet räknar upp Emils två bolag")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert all(name in ctx.failure.problem["detail"] for name in (BYGG, KONSULT))


@then("felet är likadant som för ett bolag som inte finns")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    missing = ctx.refused(lambda: ctx.chat().change("valj_bolag", namn="Finns Inte AB"))
    assert ctx.failure.problem == missing


@then(parsers.parse('felet anger bolaget "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    assert ctx.failure is not None and name in ctx.failure.problem["detail"]


@then("inget är sparat")
def _(ctx: Ctx) -> None:
    assert [ctx.texts(name) for name in ctx.companies] == [0, 0]


@then("är båda svaren lika")
def _(ctx: Ctx) -> None:
    first, second = ctx.answers
    assert first == second


@then("finns båda bolagen i svaret")
def _(ctx: Ctx) -> None:
    assert all(name in str(ctx.answers[0]) for name in (BYGG, KONSULT))


@then("säger svaret att raden inte finns och inget är ändrat")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert [e["code"] for e in ctx.failure.problem["errors"]] == ["UNKNOWN_ROW"]
    assert statuses(ctx, KONSULT) == ctx.before


@then('kräver alla verktyg "bolagskod" utom de som är undantagna i specen')
def _(ctx: Ctx) -> None:
    takes = {t.name for t in ctx.tools if "bolagskod" in t.input_schema["properties"]}
    needs = {t.name for t in ctx.tools if "bolagskod" in t.input_schema.get("required", [])}
    names = {tool.name for tool in ctx.tools}
    assert takes == names - WITHOUT_KEY
    assert needs == takes - {"klarmarkera"}


@then("inget verktyg har en parameter för tenant")
def _(ctx: Ctx) -> None:
    for tool in ctx.tools:
        names = set(tool.input_schema["properties"])
        assert not [name for name in names if "tenant" in name or name == "ctx"], tool.name
        assert "bolag" not in names, tool.name


@then(parsers.parse('nekas anropet både utan kod och med koden för "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    assert name == KONSULT
    missing, wrong = ctx.responses
    assert (missing.status_code, missing.json()["code"]) == (403, "COMPANY_KEY_MISSING")
    assert (wrong.status_code, wrong.json()["code"]) == (403, "UNKNOWN_COMPANY_KEY")


def age(ctx: Ctx, name: str, *, hours: int) -> None:
    """Make the key of a chat older."""
    with ctx.server.db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE company_keys SET expires_at = expires_at - make_interval(hours => :hours)"
                " WHERE tenant_id = :id"
            ),
            {"hours": hours, "id": ctx.companies[name]},
        )


def statuses(ctx: Ctx, name: str) -> list[str]:
    return [row["status"] for row in ctx.own(name).rows(fran=START, till="2028-12-31")]


# --- Rules from the spec without a scenario ---


def test_every_tool_of_a_company_is_at_the_common_address(ctx: Ctx) -> None:
    own = {tool.name: tool for tool in ctx.own(BYGG).claude.tools()}
    common = {tool.name: tool for tool in ctx.chat().tools()}
    assert set(common) == set(own) | WITHOUT_KEY
    for name in set(own) - {"klarmarkera"}:
        before, after = own[name].input_schema, common[name].input_schema
        kept = {k: v for k, v in after["properties"].items() if k != "bolagskod"}
        assert kept == before["properties"], name
        assert set(after["required"]) == {*before.get("required", []), "bolagskod"}, name
        assert common[name].annotations == own[name].annotations
        assert common[name].description == own[name].description


def test_every_answer_is_from_the_company_of_the_key(ctx: Ctx) -> None:
    """Every reading tool that can be asked without more than the key."""
    keys = {name: ctx.choose(name) for name in (BYGG, KONSULT)}
    asked = 0
    for tool in ctx.chat().tools():
        assert tool.annotations is not None
        if tool.annotations.read_only_hint and tool.input_schema.get("required") == ["bolagskod"]:
            for name, key in keys.items():
                try:
                    answer = ctx.chat().use(tool.name, bolagskod=key)
                except ToolFailed as failure:  # A new company lacks what some tools need.
                    assert failure.problem["code"] not in ("UNEXPECTED", "UNKNOWN_COMPANY_KEY")
                    continue
                assert answer["bolag"] == name, tool.name
                asked += 1
    assert asked >= 6


def test_the_companies_are_listed_with_the_role(ctx: Ctx) -> None:
    ctx.company("Hemliga AB", role=None)
    ctx.server.role(ctx.companies[KONSULT], ctx.emil, Role.READER)
    assert ctx.chat().use("visa_bolag")["bolag"] == [
        {"namn": BYGG, "roll": "ansvarig"},
        {"namn": KONSULT, "roll": "läsare"},
    ]


def test_who_has_no_role_sees_their_id(ctx: Ctx) -> None:
    for use in (
        lambda: ctx.chat("login|okänd").use("visa_bolag"),
        lambda: ctx.chat("login|okänd").change("valj_bolag", namn=BYGG),
    ):
        problem = ctx.refused(use)
        assert problem["code"] == "NOT_A_MEMBER" and "login|okänd" in problem["detail"]


def test_spaces_around_the_name_do_not_matter(ctx: Ctx) -> None:
    assert ctx.chat().change("valj_bolag", namn=f"  {BYGG.upper()} ")["bolag"] == BYGG


@pytest.mark.parametrize("name", ["ÅÄÖ & Söner", "&&&", "Å" * 200])
def test_every_name_gives_a_key_that_works(ctx: Ctx, name: str) -> None:
    ctx.company(name)
    key = ctx.choose(name)
    assert re.fullmatch(r"[a-z0-9-]{8,60}", key)
    assert ctx.chat().use("vilket_bolag", bolagskod=key)["bolag"] == name


def test_a_new_choice_gives_a_new_key_and_the_old_one_works(ctx: Ctx) -> None:
    first, second = ctx.choose(BYGG), ctx.choose(BYGG)
    assert first != second
    for key in (first, second):
        assert ctx.chat().use("vilket_bolag", bolagskod=key)["bolag"] == BYGG


def test_the_same_call_id_for_another_company_gives_another_key(ctx: Ctx) -> None:
    chat = ctx.chat()
    one, other = (chat.use("valj_bolag", namn=n, anrop_id="a-1") for n in (BYGG, KONSULT))
    assert (one["bolag"], other["bolag"]) == (BYGG, KONSULT)
    assert one["bolagskod"] != other["bolagskod"]


def test_a_key_works_for_almost_a_day(ctx: Ctx) -> None:
    key = ctx.choose(BYGG)
    age(ctx, BYGG, hours=23)
    assert ctx.chat().use("vilket_bolag", bolagskod=key)["bolag"] == BYGG


def test_someone_elses_expired_key_does_not_show_the_company(ctx: Ctx) -> None:
    ctx.server.role(ctx.companies[BYGG], ctx.auditor, Role.READER)
    key = ctx.choose(BYGG, ctx.auditor)
    age(ctx, BYGG, hours=25)
    problem = ctx.refused(lambda: ctx.chat().use("vilket_bolag", bolagskod=key))
    assert problem["code"] == "UNKNOWN_COMPANY_KEY" and BYGG not in problem["detail"]


def test_a_key_is_not_a_login(ctx: Ctx) -> None:
    """Without a token the key opens nothing, neither at the server nor in the API."""
    key = ctx.choose(BYGG)

    async def ask() -> list[int]:
        async with ctx.server.http(None) as http:
            headers = {"Company-Key": key}
            tenant = ctx.companies[BYGG]
            return [
                (await http.post("/alla-bolag/mcp", json={}, headers=headers)).status_code,
                (await http.get(f"/bolag/{tenant}/api/mig", headers=headers)).status_code,
            ]

    assert ctx.server.portal.call(ask) == [401, 401]


def test_the_api_takes_the_common_login_with_the_key_of_the_company(ctx: Ctx) -> None:
    response = ctx.api(BYGG, ctx.choose(BYGG))
    assert (response.status_code, response.json()["bolag"]) == (200, BYGG)


@pytest.mark.parametrize("key", ["", " ", "med blanksteg", "å" * 8, "x" * 5000, "a\r\nb: c"])
def test_a_strange_key_is_only_unknown(ctx: Ctx, key: str) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.chat().use("vilket_bolag", bolagskod=key)
    assert caught.value.problem.get("code", "UNKNOWN_COMPANY_KEY") == "UNKNOWN_COMPANY_KEY"


def test_a_row_is_marked_as_in_the_company_only_with_the_key(ctx: Ctx) -> None:
    """With the key ``klarmarkera`` is the tool of the company, and not that of all of them."""
    ctx.own(BYGG).onboard()
    [row, *_] = ctx.own(BYGG).rows(fran=START, till="2028-12-31")
    code, key = [row["kod"]], ctx.choose(BYGG)
    with_key = ctx.chat().change("klarmarkera", rader=code, klar=True, bolagskod=key)
    assert with_key["bolag"] == BYGG and "bolag" not in with_key["andrade"][0]
    without = ctx.chat().change("klarmarkera", rader=code, klar=False)
    assert "bolag" not in without and without["andrade"][0]["bolag"] == BYGG


def test_an_approved_reconciliation_is_not_undone_with_the_key_either(ctx: Ctx) -> None:
    """The same refusal as in the company's own calendar, and not that of all companies."""
    at = datetime(2027, 2, 10, 12, tzinfo=UTC)
    overrides = ctx.server.app.dependency_overrides
    overrides[calendar_tools.now] = lambda: at
    try:
        own, key = ctx.own(BYGG), ctx.choose(BYGG)
        own.onboard()
        reconciles(own)
        approve(own)
        rows = own.rows(fran=START, till="2027-06-30")
        [row] = [r for r in rows if r["aktivitet"] == "avstämning" and r["status"] == "klar"]
        problem = ctx.refused(
            lambda: ctx.chat().change("klarmarkera", rader=[row["kod"]], klar=False, bolagskod=key)
        )
        assert [error["code"] for error in problem["errors"]] == ["RECONCILED"]
        assert "valj_bolag" not in problem["detail"]
    finally:
        del overrides[calendar_tools.now]


def test_the_database_shows_a_user_only_their_own_keys(ctx: Ctx) -> None:
    ctx.server.role(ctx.companies[BYGG], ctx.auditor, Role.READER)
    ctx.choose(BYGG, ctx.auditor)
    own = ctx.choose(BYGG)
    with ctx.server.db.app.begin() as conn:
        count = text("SELECT count(*) FROM company_keys")
        assert conn.execute(count).scalar_one() == 0
        conn.execute(
            text(
                "SELECT set_config('app.issuer', :issuer, true),"
                " set_config('app.subject', :subject, true)"
            ),
            {"issuer": ctx.server.login.issuer, "subject": ctx.emil},
        )
        assert conn.execute(text("SELECT key FROM company_keys")).scalars().all() == [own]


@pytest.mark.parametrize(
    "change", ["UPDATE company_keys SET expires_at = now()", "DELETE FROM company_keys"]
)
def test_the_app_cannot_change_or_remove_a_key(ctx: Ctx, change: str) -> None:
    with pytest.raises(DBAPIError, match="permission denied"), ctx.server.db.app.begin() as conn:
        conn.execute(text(change))


def test_the_instructions_say_how_to_choose(ctx: Ctx) -> None:
    said = ctx.chat().instructions()
    for words in ("valj_bolag", "bolagskod", "aldrig", "minne", "annan chatt", "underlag", "fråga"):
        assert words in said
    assert "bolagets anslutning behövs" not in said
    [choose] = [tool for tool in ctx.chat().tools() if tool.name == "valj_bolag"]
    assert choose.annotations is not None and choose.annotations.read_only_hint is False
