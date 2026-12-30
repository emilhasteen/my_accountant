"""Acceptance tests for a new company, bound to specs/mcp/nytt-bolag.feature.

Everything goes through the MCP server, with a copy of the part of Auth0 that is used. The
shape of the answers, where the spec is silent, is fixed here:

* ``skapa_bolag`` answers ``bolag``, ``adress`` and ``nasta_steg``, a list of texts.
* The refusals are ``NOT_ALLOWED`` with the user's id, ``COMPANY_EXISTS``, ``NOT_CONFIGURED``
  with the names of the settings, ``LOGIN_UNAVAILABLE`` and ``LOGIN_LIMIT_REACHED``.
* Names are compared without regard to case and spaces. A name has at most 200 characters.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID, uuid4

import pytest
from conftest import Auth0, Claude, Database, Server, ToolFailed, running
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_all_companies import ClaudeForAll, LoginForAll

from my_accountant.api.access import Role
from my_accountant.api.config import CreationSettings
from my_accountant.db.session import tenant_session
from my_accountant.mcp import new_company

scenarios("mcp/nytt-bolag.feature")


@dataclass
class Ctx:
    server: Server
    auth0: Auth0
    emil: str
    all: ClaudeForAll
    settings: CreationSettings
    answers: list[dict[str, Any]] = field(default_factory=lambda: [])
    failure: ToolFailed | None = None
    call_id: str = "a-1"
    before: list[tuple[Any, ...]] = field(default_factory=lambda: [])
    tenant_c: UUID | None = None

    def configure(self, **changes: Any) -> None:
        self.settings = replace(self.settings, **changes)
        settings = self.settings
        self.server.app.dependency_overrides[new_company.settings] = lambda: settings

    def create(self, name: str = "Exempel AB", call_id: str = "") -> dict[str, Any]:
        """A failure is kept, and an answer is added to the others."""
        self.failure = None
        try:
            answer = self.all.use("skapa_bolag", namn=name, anrop_id=call_id or self.call_id)
        except ToolFailed as failure:
            self.failure = failure
            return {}
        self.answers.append(answer)
        return answer

    @property
    def code(self) -> str:
        return self.failure.problem["code"] if self.failure else ""

    @property
    def detail(self) -> str:
        return self.failure.problem["detail"] if self.failure else ""

    def roles(self) -> list[tuple[Any, ...]]:
        """Every role of Emil: the name of the company, its id and the role."""
        with self.server.db.owner.begin() as conn:
            query = (
                "SELECT t.name, t.tenant_id, m.role FROM members m JOIN tenants t"
                " USING (tenant_id) WHERE m.subject = :subject ORDER BY t.name"
            )
            return [tuple(row) for row in conn.execute(text(query), {"subject": self.emil})]

    def companies(self) -> int:
        with self.server.db.owner.begin() as conn:
            return conn.execute(text("SELECT count(*) FROM tenants")).scalar_one()

    def existing(self, name: str, subject: str, role: Role = Role.MANAGER) -> UUID:
        tenant = self.server.db.new_tenant()
        with self.server.db.owner.begin() as conn:
            conn.execute(
                text("UPDATE tenants SET name = :name WHERE tenant_id = :id"),
                {"name": name, "id": tenant},
            )
        self.server.role(tenant, subject, role)
        return tenant

    def own_connection(self) -> Claude:
        """Emil's chat with the new company, through the address in the answer."""
        base = f"{self.server.login.base_url}/bolag/"
        address: str = self.answers[-1]["adress"]
        assert address.startswith(base) and address.endswith("/mcp")
        tenant = UUID(address.removeprefix(base).removesuffix("/mcp"))
        return Claude(self.server, tenant, self.emil)


@pytest.fixture(scope="module")
def server(db: Database) -> Iterator[Server]:
    login = LoginForAll()
    with running(db, login) as server:
        yield server
    login.server.shutdown()


@pytest.fixture
def ctx(server: Server) -> Iterator[Ctx]:
    emil = f"login|{uuid4()}"
    auth0 = Auth0()
    settings = CreationSettings(frozenset({emil}), auth0.url, auth0.client_id, auth0.client_secret)
    ctx = Ctx(server, auth0, emil, ClaudeForAll(server, UUID(int=0), emil), settings)
    ctx.configure()
    yield ctx
    auth0.server.shutdown()


# --- Scenarios ---


@given("att Emil får skapa bolag")
def _(ctx: Ctx) -> None:
    assert ctx.emil in ctx.settings.creators


@given(parsers.parse('att Emil har skapat bolaget "{name}"'))
@when(parsers.parse('Emil skapar bolaget "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.create(name)


@given("en användare som är ansvarig i tenant A men inte får skapa bolag")
def _(ctx: Ctx) -> None:
    ctx.existing("Bolaget A", ctx.emil)
    ctx.configure(creators=frozenset({"login|någon annan"}))
    ctx.before = ctx.roles()


@given(parsers.parse('att Emil har en roll i bolaget "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.existing(name, ctx.emil, Role.READER)
    ctx.before = ctx.roles()


@given("att inloggningstjänsten ligger nere")
def _(ctx: Ctx) -> None:
    ctx.auth0.down = True


@given("att inloggningstjänsten inte tar emot fler adresser")
def _(ctx: Ctx) -> None:
    ctx.auth0.limit = 0


@given("en server utan nyckel till inloggningstjänsten")
def _(ctx: Ctx) -> None:
    ctx.configure(client_secret="")


@given("tenant C, där Emil inte har någon roll")
def _(ctx: Ctx) -> None:
    ctx.tenant_c = ctx.existing("Exempel AB", "login|någon annan")


@when(parsers.parse('samma anrop om att skapa "{name}" skickas två gånger'))
def _(ctx: Ctx, name: str) -> None:
    ctx.create(name)
    ctx.create(name)


@when(parsers.parse('användaren skapar bolaget "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.create(name)


@when("bolagets uppgifter visas i dess egen anslutning")
def _(ctx: Ctx) -> None:
    ctx.answers.append(
        ctx.own_connection().use("visa_bolagsuppgifter") | {"adress": ctx.answers[-1]["adress"]}
    )


@then(parsers.parse('är Emil ansvarig i "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    [(found, _, role)] = ctx.roles()
    assert (found, role) == (name, "MANAGER")
    assert ctx.own_connection().use("vilket_bolag") == {"bolag": name, "roll": "ansvarig"}


@then("bolagets adress finns hos inloggningstjänsten")
def _(ctx: Ctx) -> None:
    assert ctx.auth0.lets_claude_in(ctx.answers[-1]["adress"])


@then("svaret visar adressen och hur den läggs till i Claude")
def _(ctx: Ctx) -> None:
    answer = ctx.answers[-1]
    assert answer["bolag"] == "Exempel AB"
    steps = " ".join(answer["nasta_steg"])
    assert "Connectors" in steps and "visa_bolagsuppgifter" in steps


@then("finns en fråga för varje obligatorisk uppgift")
def _(ctx: Ctx) -> None:
    answer = ctx.answers[-1]
    assert answer["uppgifter"] == {}
    mandatory = {q["uppgift"] for q in answer["saknas"] if q["obligatorisk"]}
    assert {"bolagsform", "momsperiod"} <= mandatory
    assert "organisationsnummer" not in mandatory
    assert all(question["fraga"] for question in answer["saknas"])


@then("finns ett enda bolag och båda svaren visar samma adress")
def _(ctx: Ctx) -> None:
    first, second = ctx.answers
    assert first == second
    assert len(ctx.roles()) == 1
    assert (len(ctx.auth0.apis), len(ctx.auth0.grants)) == (1, 1)


@then(parsers.parse('nekas det med felet "{code}" och inget skapas'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.code == code
    assert ctx.emil in ctx.detail  # So that it can be added to the settings.
    assert ctx.roles() == ctx.before
    assert ctx.auth0.requests == []


@then("skapas inget och svaret säger att bolaget redan finns")
def _(ctx: Ctx) -> None:
    assert ctx.code == "COMPANY_EXISTS"
    assert "Exempel AB" in ctx.detail
    assert ctx.roles() == ctx.before
    assert ctx.auth0.requests == []


@then("finns inget nytt bolag och svaret säger vad som gick fel")
def _(ctx: Ctx) -> None:
    assert ctx.code == "LOGIN_UNAVAILABLE"
    assert ctx.roles() == []


@then("samma anrop lyckas när tjänsten svarar igen")
def _(ctx: Ctx) -> None:
    ctx.auth0.down = False
    ctx.create()
    assert [name for name, _, _ in ctx.roles()] == ["Exempel AB"]


@then("finns inget nytt bolag och svaret säger att gränsen är nådd")
def _(ctx: Ctx) -> None:
    assert ctx.code == "LOGIN_LIMIT_REACHED"
    assert "gräns" in ctx.detail
    assert ctx.roles() == []


@then("skapas inget och svaret säger vilken inställning som saknas")
def _(ctx: Ctx) -> None:
    assert ctx.code == "NOT_CONFIGURED"
    assert "AUTH_ADMIN_CLIENT_SECRET" in ctx.detail
    assert "AUTH_ADMIN_CLIENT_ID" not in ctx.detail
    assert ctx.roles() == []


@then("kalendern för alla bolag fungerar som vanligt")
def _(ctx: Ctx) -> None:
    ctx.existing("Bolaget A", ctx.emil)
    [without] = ctx.all.use("visa_alla_kalendrar")["utan_kalender"]
    assert without["bolag"] == "Bolaget A"


@then("är tenant C:s roller oförändrade")
def _(ctx: Ctx) -> None:
    [(_, tenant, _)] = ctx.roles()
    assert tenant != ctx.tenant_c
    with ctx.server.db.owner.begin() as conn:
        query = text("SELECT subject, role FROM members WHERE tenant_id = :id")
        found = conn.execute(query, {"id": ctx.tenant_c}).all()
    assert [tuple(row) for row in found] == [("login|någon annan", "MANAGER")]


# --- Once, however it is sent ---


def test_the_same_call_at_the_same_time_gives_one_company(ctx: Ctx) -> None:
    before = ctx.companies()
    with ThreadPoolExecutor(6) as pool:
        calls = [
            pool.submit(ctx.all.use, "skapa_bolag", namn="Exempel AB", anrop_id="a-1")
            for _ in range(6)
        ]
        answers = [call.result() for call in calls]
    assert all(answer == answers[0] for answer in answers)
    assert ctx.companies() == before + 1
    assert len(ctx.auth0.apis) == 1


def test_the_same_name_at_the_same_time_gives_one_company(ctx: Ctx) -> None:
    """Claude can give up on an answer and ask again as if it were something new."""

    def create(call_id: str) -> str:
        try:
            ctx.all.use("skapa_bolag", namn="Exempel AB", anrop_id=call_id)
        except ToolFailed as failure:
            return failure.problem["code"]
        return "OK"

    with ThreadPoolExecutor(4) as pool:
        outcomes = list(pool.map(create, ["a-1", "a-2", "a-3", "a-4"]))
    assert sorted(outcomes) == ["COMPANY_EXISTS"] * 3 + ["OK"]
    assert len(ctx.roles()) == 1


def test_a_call_id_is_good_for_one_company(ctx: Ctx) -> None:
    ctx.create("Exempel AB")
    ctx.create("Annat AB")
    assert ctx.code == "IDEMPOTENCY_KEY_REUSED"
    assert [name for name, _, _ in ctx.roles()] == ["Exempel AB"]


def test_two_users_can_use_the_same_call_id_and_name(ctx: Ctx) -> None:
    other = ClaudeForAll(ctx.server, UUID(int=0), f"login|{uuid4()}")
    ctx.configure(creators=frozenset({ctx.emil, other.subject}))
    mine = ctx.create()
    theirs = other.use("skapa_bolag", namn="Exempel AB", anrop_id="a-1")
    assert mine["adress"] != theirs["adress"]
    assert len(ctx.roles()) == 1


def test_a_removed_role_does_not_come_back_with_the_same_call(ctx: Ctx) -> None:
    ctx.create()
    with ctx.server.db.owner.begin() as conn:
        conn.execute(text("DELETE FROM members WHERE subject = :s"), {"s": ctx.emil})
    ctx.create()
    assert ctx.failure is not None
    assert ctx.roles() == []


# --- The name ---


def test_spaces_around_and_inside_the_name_are_tidied(ctx: Ctx) -> None:
    assert ctx.create("  Exempel   AB ")["bolag"] == "Exempel AB"
    ctx.create("EXEMPEL  ab", "a-2")
    assert ctx.code == "COMPANY_EXISTS"


@pytest.mark.parametrize("name", ["", "   ", "Exempel\nAB", "Exempel\x00AB", "x" * 201])
def test_an_unusable_name_creates_nothing(ctx: Ctx, name: str) -> None:
    ctx.create(name)
    assert ctx.failure is not None
    assert ctx.roles() == []
    assert ctx.auth0.requests == []


# --- What is allowed ---


def test_no_one_may_create_when_no_one_is_named(ctx: Ctx) -> None:
    ctx.configure(creators=frozenset())
    ctx.create()
    assert ctx.code == "NOT_ALLOWED"


def test_an_error_never_shows_the_key(ctx: Ctx) -> None:
    ctx.configure(client_secret="fel-hemlighet")
    ctx.create()
    assert ctx.code == "LOGIN_REFUSED"
    assert "fel-hemlighet" not in str(ctx.failure)
    assert ctx.roles() == []


def test_the_first_company_can_be_created_by_someone_without_any(ctx: Ctx) -> None:
    ctx.create()
    [without] = ctx.all.use("visa_alla_kalendrar")["utan_kalender"]
    assert without["bolag"] == "Exempel AB"


def test_the_tool_changes_something_and_takes_no_tenant(ctx: Ctx) -> None:
    [tool] = [tool for tool in ctx.all.tools() if tool.name == "skapa_bolag"]
    assert tool.annotations is not None and tool.annotations.read_only_hint is False
    assert set(tool.input_schema["properties"]) == {"namn", "fran", "uppgifter", "anrop_id"}
    of_a_company = Claude(ctx.server, ctx.existing("Bolaget A", ctx.emil), ctx.emil)
    assert "skapa_bolag" not in {tool.name for tool in of_a_company.tools()}


# --- The database ---

CREATE = text("SELECT create_company(:name, :issuer, :subject)")


def test_the_function_cannot_touch_a_company_that_exists(ctx: Ctx) -> None:
    tenant = ctx.existing("Bolaget C", "login|någon annan")
    who = {"issuer": ctx.server.login.issuer, "subject": ctx.emil}
    with tenant_session(ctx.server.db.app, tenant) as conn:
        assert conn.execute(CREATE, {"name": "Kapat AB", **who}).scalar_one() is False
    assert ctx.roles() == []
    with tenant_session(ctx.server.db.app, tenant) as conn:
        assert conn.execute(text("SELECT name FROM tenants")).scalar_one() == "Bolaget C"


def test_only_the_function_can_add_companies_and_roles(ctx: Ctx) -> None:
    tenant = uuid4()
    for statement in (
        "INSERT INTO tenants (tenant_id, name) VALUES (:id, 'x')",
        "INSERT INTO members (tenant_id, issuer, subject, role) VALUES (:id, 'i', 's', 'MANAGER')",
    ):
        with (
            pytest.raises(DBAPIError, match="permission denied"),
            tenant_session(ctx.server.db.app, tenant) as conn,
        ):
            conn.execute(text(statement), {"id": tenant})


def test_the_fetching_role_cannot_create_companies(ctx: Ctx) -> None:
    with (
        pytest.raises(DBAPIError, match="permission denied"),
        tenant_session(ctx.server.db.sync, uuid4()) as conn,
    ):
        conn.execute(CREATE, {"name": "x", "issuer": "i", "subject": "s"})


def test_the_function_works_for_an_owner_who_is_not_a_superuser(ctx: Ctx) -> None:
    """In production row level security also holds for the owner of the tables."""
    tenant = uuid4()
    owner = f"agare_{uuid4().hex[:8]}"
    with ctx.server.db.owner.connect() as conn, conn.begin() as transaction:
        conn.execute(text(f"CREATE ROLE {owner}"))
        conn.execute(text(f"GRANT CREATE ON SCHEMA public TO {owner}"))
        for table in ("tenants", "members"):
            conn.execute(text(f"ALTER TABLE {table} OWNER TO {owner}"))
        conn.execute(text(f"ALTER FUNCTION create_company(text, text, text) OWNER TO {owner}"))
        conn.execute(text("SELECT set_config('app.tenant_id', :id, true)"), {"id": str(tenant)})
        conn.execute(text("SET LOCAL ROLE app"))
        values = {"name": "Exempel AB", "issuer": "i", "subject": ctx.emil}
        assert conn.execute(CREATE, values).scalar_one() is True
        assert conn.execute(text("SELECT role FROM members")).scalar_one() == "MANAGER"
        transaction.rollback()
