"""Acceptance tests for the connection to Fortnox, bound to specs/fortnox/adapter.feature.

Claude is reached through the MCP server, the browser through the application, and Fortnox
is the stand-in in ``test_client.py``. The shape of the answers, where the spec is silent:

* ``koppla_fortnox()`` answers ``lank``.
* ``visa_fortnoxkoppling()`` answers ``status`` (``inte kopplad``, ``väntar på bekräftelse`` or
  ``kopplad``), ``kopplad`` with ``namn``, ``bekraftad`` and ``av``, and ``vantar`` with ``namn``
  and ``organisationsnummer``. The last two are None when there is nothing to show. A company
  that is connected stays so until a new approval is confirmed.
* ``bekrafta_fortnox(godkand)`` and ``ta_bort_fortnoxkoppling()`` answer the same as
  ``visa_fortnoxkoppling``. The latter adds ``i_fortnox``, what is left to do there.
  Without anything to confirm the error is ``NOTHING_TO_CONFIRM``.
* ``Fortnox.connected_client(conn)`` is the client for the company of the transaction.
  ``connection.fortnox`` is the dependency that gives the application its ``Fortnox``.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx2
import pytest
from conftest import AUDITOR, EMIL, ROOT, Claude, Database, Login, Server, ToolFailed, running
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from test_client import API, SCOPES, TOKENS, FakeFortnox, busiest

from my_accountant.api.access import Role
from my_accountant.db.session import tenant_session
from my_accountant.fortnox import FortnoxError, connection
from my_accountant.fortnox.client import NotReadOnly, reading
from my_accountant.fortnox.connection import Fortnox, FortnoxSettings
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.memory.profile import FieldChange, ProfileStore, VatPeriod
from my_accountant.rules.booking import AccountingMethod, Deferral

scenarios("fortnox/adapter.feature")

NUMBER = "556000-0001"
PERSONAL_NUMBER = "850101-1236"
NAME = "Testbolaget i Fortnox AB"
NOT_CONNECTED = {"status": "inte kopplad", "kopplad": None, "vantar": None}


@dataclass
class Ctx:
    server: Server
    fake: FakeFortnox
    fortnox: Fortnox
    tenant: UUID
    claude: Claude
    link: str = ""
    page: httpx2.Response | None = None
    answer: dict[str, Any] = field(default_factory=lambda: {})
    code: str = ""
    message: str = ""
    before: dict[str, Any] = field(default_factory=lambda: {})
    seen: list[str] = field(default_factory=lambda: [])
    """Every answer and page."""

    def use_settings(self, client_id: str, client_secret: str) -> None:
        settings = FortnoxSettings(client_id, client_secret)
        self.use(Fortnox(settings, transport=httpx2.MockTransport(self.fake.answer)))

    def use(self, fortnox: Fortnox) -> None:
        self.fortnox = fortnox
        self.server.app.dependency_overrides[connection.fortnox] = lambda: fortnox

    def tool(self, name: str, **arguments: object) -> dict[str, Any]:
        """The answer without the name of the company, or an error that is kept."""
        self.code = self.message = ""
        writes = name != "visa_fortnoxkoppling"
        try:
            answer = (self.claude.change if writes else self.claude.use)(name, **arguments)
        except ToolFailed as failure:
            self.code = failure.problem["code"]
            self.message = failure.problem["detail"]
            self.seen.append(str(failure))
            return {}
        self.seen.append(str(answer))
        assert answer.pop("bolag") == "Testbolaget"
        return answer

    def ask(self) -> str:
        self.link = self.tool("koppla_fortnox").get("lank", "")
        return self.link

    def visit(self, url: str) -> httpx2.Response:
        """What the browser shows, without any login."""

        async def visit() -> httpx2.Response:
            async with self.server.http(None) as http:
                return await http.get(url)

        self.page = self.server.portal.call(visit)
        self.seen.append(self.page.text)
        return self.page

    def approve(self, company: int = 101) -> str:
        """Ask for a link and approve in Fortnox. The address the browser came back to."""
        back = self.fake.approve(self.ask(), company)
        assert self.visit(back).status_code == 200
        return back

    def connect(self, company: int = 101) -> None:
        self.approve(company)
        self.answer = self.tool("bekrafta_fortnox", godkand=True)

    def show(self) -> dict[str, Any]:
        return self.tool("visa_fortnoxkoppling")

    def read(self, path: str = "financialyears") -> Any:
        """Read as ``fortnox/hamtning`` will. An error is kept."""
        self.code = self.message = ""
        try:
            with tenant_session(self.server.db.app, self.tenant) as conn:
                client = self.fortnox.connected_client(conn)
            return client.get(path).json()
        except FortnoxError as error:
            self.code, self.message = error.code, error.detail
            self.seen.append(str(error))
            return None

    def profile(self, form: CompanyForm, number: str | None) -> None:
        start = date(2026, 1, 1)
        dated = {
            "year_end_month": 12,
            "accounting_method": AccountingMethod.ACCRUAL,
            "vat_period": VatPeriod.QUARTER,
            "booking_deferral": Deferral.NONE,
            "normal_turnover": Money(90_000_000),
            "is_employer": False,
            "has_preliminary_tax": True,
            "eu_trade": False,
            "large_taxpayer": False,
        }
        changes = [FieldChange("company_form", form)]
        changes += [FieldChange(name, value, start) for name, value in dated.items()]
        if number is not None:
            changes.append(FieldChange("organisation_number", number))
        with tenant_session(self.server.db.app, self.tenant) as conn:
            store = ProfileStore(conn)
            store.approve(store.propose(changes, "Nytt bolag", EMIL).id, EMIL)

    def other(self) -> Ctx:
        """The same application and Fortnox, for one more company."""
        return new_ctx(self.server, self.fake, self.fortnox)

    def saved(self) -> str:
        """Everything in the database, as text."""
        with self.server.db.owner.connect() as conn:
            tables = conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))
            return "\n".join(
                str(row)
                for table in tables.scalars().all()
                for row in conn.execute(text(f'SELECT t::text FROM "{table}" t')).scalars()
            )


def new_ctx(server: Server, fake: FakeFortnox, fortnox: Fortnox) -> Ctx:
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    ctx = Ctx(server, fake, fortnox, tenant, Claude(server, tenant))
    ctx.use(fortnox)
    return ctx


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        yield server


@pytest.fixture
def ctx(server: Server) -> Ctx:
    with server.db.owner.begin() as conn:  # the companies in Fortnox are the same in every test
        conn.execute(text("DELETE FROM fortnox_connections"))
    fake = FakeFortnox()
    return new_ctx(server, fake, fake.app())


# --- Connecting ---


@given("ett bolag utan koppling")
def _(ctx: Ctx) -> None:
    assert ctx.show() == NOT_CONNECTED


@when("Emil ber om en koppling, godkänner i Fortnox och bekräftar i Claude")
@given("ett kopplat bolag")
@given("en klient för ett kopplat bolag")
def _(ctx: Ctx) -> None:
    ctx.connect()


@then("är bolaget kopplat")
def _(ctx: Ctx) -> None:
    assert ctx.show()["status"] == "kopplad"
    assert ctx.read() == {"FinancialYears": [{"Id": 1}]}


@then("visar kopplingen bolagets namn i Fortnox")
def _(ctx: Ctx) -> None:
    shown = ctx.show()["kopplad"]
    assert (shown["namn"], shown["av"]) == (NAME, EMIL)
    confirmed = datetime.fromisoformat(shown["bekraftad"])
    assert confirmed == datetime.fromtimestamp(ctx.fake.now, UTC)


@given("att Emil har godkänt i Fortnox men inte bekräftat i Claude")
def _(ctx: Ctx) -> None:
    ctx.approve()
    assert ctx.show()["status"] == "väntar på bekräftelse"


@when("något ska läsas från Fortnox")
def _(ctx: Ctx) -> None:
    ctx.read()


@then(parsers.parse('blir felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.code == code
    assert ctx.message


@given("ett bolag med ett organisationsnummer i sina uppgifter")
def _(ctx: Ctx) -> None:
    ctx.profile(CompanyForm.AB, NUMBER)


@given("att ett bolag med ett annat nummer godkändes i Fortnox")
def _(ctx: Ctx) -> None:
    ctx.fake.companies[202] = ("Fel bolag AB", "556000-0002")
    ctx.approve(202)
    assert ctx.show()["vantar"] == {"namn": "Fel bolag AB", "organisationsnummer": "stämmer inte"}


@when("Emil bekräftar kopplingen")
def _(ctx: Ctx) -> None:
    ctx.tool("bekrafta_fortnox", godkand=True)


@given("en enskild firma som har godkänts i Fortnox")
def _(ctx: Ctx) -> None:
    ctx.profile(CompanyForm.EF, PERSONAL_NUMBER)
    ctx.fake.companies[101] = ("Emils firma", PERSONAL_NUMBER)
    ctx.approve()


@when("kopplingen visas i Claude")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.show()


@then("finns numret inte i svaret")
def _(ctx: Ctx) -> None:
    waiting = {"namn": "Emils firma", "organisationsnummer": "stämmer"}
    assert ctx.answer["vantar"] == waiting
    ctx.tool("bekrafta_fortnox", godkand=True)
    ctx.show()
    for shown in ctx.seen:
        assert "850101" not in shown and "-1236" not in shown


# --- The link ---


@given("en länk som redan har använts")
def _(ctx: Ctx) -> None:
    ctx.link = ctx.approve()
    ctx.before = ctx.show()


@when("Fortnox skickar tillbaka webbläsaren med samma state igen")
def _(ctx: Ctx) -> None:
    """With a code for another company that still works."""
    ctx.fake.companies[202] = ("Någon annans AB", "556000-0002")
    used = state(ctx.link)
    back = ctx.fake.approve(ctx.ask(), 202)
    assert ctx.visit(back.replace(state(back), used)).status_code == 400


@given("en länk som skapades för 16 minuter sedan")
def _(ctx: Ctx) -> None:
    ctx.before = ctx.show()
    ctx.ask()
    ctx.fake.now += 16 * 60


@when("Fortnox skickar tillbaka webbläsaren")
def _(ctx: Ctx) -> None:
    ctx.visit(ctx.fake.approve(ctx.link))


@then("ändras inget")
def _(ctx: Ctx) -> None:
    assert ctx.show() == ctx.before


@then("säger sidan att Emil behöver be om en ny länk")
def _(ctx: Ctx) -> None:
    assert ctx.page is not None
    assert ctx.page.status_code == 400
    assert "ny länk" in ctx.page.text


@given("att tenant A är kopplad till ett bolag i Fortnox")
def _(ctx: Ctx) -> None:
    with ctx.server.db.owner.begin() as conn:
        conn.execute(
            text("UPDATE tenants SET name = 'Hemliga A' WHERE tenant_id = :id"), {"id": ctx.tenant}
        )
    back = ctx.fake.approve(ctx.claude.change("koppla_fortnox")["lank"])
    assert ctx.visit(back).status_code == 200
    assert ctx.claude.change("bekrafta_fortnox", godkand=True)["status"] == "kopplad"


@when("tenant B försöker koppla samma bolag", target_fixture="b")
def _(ctx: Ctx) -> Ctx:
    b = ctx.other()
    b.connect()
    return b


@then(parsers.parse('blir felet "{code}" utan att tenant A nämns'))
def _(ctx: Ctx, b: Ctx, code: str) -> None:
    assert b.code == code
    assert "Hemliga A" not in b.message and str(ctx.tenant) not in b.message
    assert b.read() is None and b.code == "NOT_CONNECTED"
    assert ctx.read() is not None


@given("en användare med rollen läsare")
def _(ctx: Ctx) -> None:
    ctx.connect()
    ctx.server.role(ctx.tenant, AUDITOR, Role.READER)
    ctx.claude = Claude(ctx.server, ctx.tenant, AUDITOR)


@when("användaren ber om en koppling")
def _(ctx: Ctx) -> None:
    ctx.ask()


# --- Only reading ---


@when(parsers.parse('ett anrop med "{method}" försöker nå Fortnox API'))
def _(ctx: Ctx, method: str) -> None:
    ctx.fake.sent.clear()
    # What every client reads through.
    with reading(httpx2.MockTransport(ctx.fake.answer)) as http, pytest.raises(NotReadOnly):
        http.request(method, f"{API}vouchers", json={"Voucher": {}})


@then("stoppas anropet innan det lämnar appen")
def _(ctx: Ctx) -> None:
    assert ctx.fake.sent == []


@when("Fortnox svarar med en omdirigering till en annan adress")
def _(ctx: Ctx) -> None:
    ctx.fake.sent.clear()
    away = {"Location": "https://evil.example/3/financialyears"}
    ctx.fake.answers = [httpx2.Response(302, headers=away)]
    ctx.read()


@then("följs den inte")
def _(ctx: Ctx) -> None:
    # The stand-in would also have failed on any other host.
    assert ctx.code == "FORTNOX_UNAVAILABLE"
    assert [sent.url for sent in ctx.fake.to_api()] == [f"{API}financialyears"]


@given("en token som har gått ut")
def _(ctx: Ctx) -> None:
    ctx.connect()
    ctx.read()
    ctx.fake.now += 3600
    ctx.fake.sent.clear()


@when("en ny hämtas")
def _(ctx: Ctx) -> None:
    assert ctx.read() is not None


@then("går anropet till Fortnox inloggning och inte till dess API")
def _(ctx: Ctx) -> None:
    assert [(sent.method, sent.url) for sent in ctx.fake.sent] == [
        ("POST", TOKENS),
        ("GET", f"{API}financialyears"),
    ]


@given("30 anrop för samma bolag inom en sekund")
def _(ctx: Ctx) -> None:
    ctx.connect()
    ctx.fake.now += 60
    ctx.fake.sent.clear()


@when("de skickas")
def _(ctx: Ctx) -> None:
    for _ in range(30):
        assert ctx.read() is not None


@then("skickas högst 25 inom de första 5 sekunderna och resten köas")
def _(ctx: Ctx) -> None:
    times = [sent.at for sent in ctx.fake.to_api()]
    assert len(times) == 30
    assert busiest(times) == 25


@given("ett kopplat bolag vars godkännande har tagits bort i Fortnox")
def _(ctx: Ctx) -> None:
    ctx.connect()
    ctx.fake.consents.clear()


@then(parsers.parse('blir felet "{code}" som säger att bolaget behöver kopplas igen'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.code == code
    assert "koppla_fortnox" in ctx.message


@given("en server utan nycklar till Fortnox")
def _(ctx: Ctx) -> None:
    ctx.use_settings("", "")


@when("appen startar")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.claude.use("vilket_bolag")


@then("fungerar allt utom verktygen för Fortnox")
def _(ctx: Ctx) -> None:
    assert ctx.answer["roll"] == "ansvarig"
    assert ctx.ask() == ""
    assert ctx.code == "NOT_CONFIGURED"
    assert "FORTNOX_CLIENT_ID" in ctx.message and "FORTNOX_CLIENT_SECRET" in ctx.message


# --- Rules from the spec without a scenario ---


def state(url: str) -> str:
    return parse_qs(urlsplit(url).query)["state"][0]


def test_the_link_asks_for_a_service_account_and_nothing_more(ctx: Ctx) -> None:
    asked = parse_qs(urlsplit(ctx.ask()).query)
    assert asked["account_type"] == ["service"]
    assert set(asked["scope"][0].split()) == SCOPES
    assert asked["redirect_uri"] == [f"{ctx.server.login.base_url}/fortnox/klar"]
    assert len(state(ctx.link)) >= 43
    assert state(ctx.ask()) != asked["state"][0]


def app_log(caplog: pytest.LogCaptureFixture) -> str:
    """The log without the line that the browser of the test writes about its own request."""
    browser = f"HTTP Request: GET {Login.base_url}/fortnox/klar?"
    return "\n".join(line for line in caplog.text.splitlines() if browser not in line)


def test_nothing_secret_is_ever_shown_or_saved(ctx: Ctx, caplog: pytest.LogCaptureFixture) -> None:
    """Not in answers, pages, errors, the log or the database."""
    caplog.set_level(logging.DEBUG)
    ctx.connect()
    ctx.read()
    ctx.fake.answers = [httpx2.Response(500)]
    ctx.read()
    ctx.fake.consents.clear()
    ctx.fake.now += 3600
    ctx.read()
    ctx.approve()
    ctx.show()
    ctx.tool("ta_bort_fortnoxkoppling")
    everything = "\n".join([*ctx.seen, app_log(caplog), ctx.saved(), repr(ctx.fortnox)])
    assert len(ctx.fake.secrets) > 4
    assert not [secret for secret in ctx.fake.secrets if secret in everything]


@pytest.mark.parametrize("query", ["", "?code=x", "?state=x&code=x", "?state=%00&code=x"])
def test_the_page_does_nothing_without_a_state(ctx: Ctx, query: str) -> None:
    ctx.fake.sent.clear()
    assert ctx.visit(f"/fortnox/klar{query}").status_code == 400
    assert ctx.fake.sent == []


def test_a_state_only_works_for_its_own_company(ctx: Ctx) -> None:
    """The random part of one link does not open another company."""
    other = ctx.other()
    mine, theirs = state(ctx.ask()), state(other.ask())
    back = ctx.fake.approve(ctx.link)
    for cut in range(1, len(mine)):
        mixed = theirs[:cut] + mine[cut:]
        if mixed not in (mine, theirs):
            assert ctx.visit(back.replace(mine, mixed)).status_code == 400
    assert ctx.show() == other.show() == NOT_CONNECTED


def test_a_link_works_for_almost_15_minutes(ctx: Ctx) -> None:
    ctx.ask()
    ctx.fake.now += 14 * 60 + 59
    assert ctx.visit(ctx.fake.approve(ctx.link)).status_code == 200


def test_a_refusal_in_fortnox_connects_nothing(ctx: Ctx) -> None:
    ctx.ask()
    page = ctx.visit(f"/fortnox/klar?error=access_denied&state={state(ctx.link)}")
    assert page.status_code == 400
    assert ctx.show() == NOT_CONNECTED


def test_a_missing_licence_is_explained(ctx: Ctx) -> None:
    ctx.ask()
    page = ctx.visit(f"/fortnox/klar?error=error_missing_license&state={state(ctx.link)}")
    assert page.status_code == 400
    assert "licens" in page.text.lower()


def test_the_page_is_safe_to_leave_open(ctx: Ctx) -> None:
    """The address holds a code, and the name comes from outside."""
    ctx.fake.companies[101] = ("<script>alert(1)</script>", NUMBER)
    ctx.approve()
    assert ctx.page is not None
    assert "<script>" not in ctx.page.text
    assert "Claude" in ctx.page.text
    assert ctx.page.headers["content-type"].startswith("text/html")
    assert ctx.page.headers["cache-control"] == "no-store"
    assert ctx.page.headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize(
    ("form", "ours", "theirs", "shown"),
    [
        (CompanyForm.AB, "556000-0001", "5560000001", "stämmer"),
        (CompanyForm.AB, "165560000001", "556000-0001", "stämmer"),
        (CompanyForm.EF, "19850101-1236", "850101-1236", "stämmer"),
        (CompanyForm.AB, "556000-0001", "", "stämmer inte"),
        (CompanyForm.AB, None, "556000-0001", "saknas i bolagets uppgifter"),
        (None, None, "556000-0001", "saknas i bolagets uppgifter"),
    ],
)
def test_the_number_is_compared_without_being_shown(
    ctx: Ctx, form: CompanyForm | None, ours: str | None, theirs: str, shown: str
) -> None:
    if form is not None:
        ctx.profile(form, ours)
    ctx.fake.companies[101] = (NAME, theirs)
    ctx.approve()
    assert ctx.show()["vantar"] == {"namn": NAME, "organisationsnummer": shown}
    ctx.tool("bekrafta_fortnox", godkand=True)
    assert ctx.code == ("WRONG_COMPANY" if shown == "stämmer inte" else "")


def test_a_no_forgets_the_approval(ctx: Ctx) -> None:
    ctx.approve()
    assert ctx.tool("bekrafta_fortnox", godkand=False) == NOT_CONNECTED
    ctx.tool("bekrafta_fortnox", godkand=True)
    assert ctx.code == "NOTHING_TO_CONFIRM"


def test_a_new_approval_changes_nothing_until_it_is_confirmed(ctx: Ctx) -> None:
    ctx.connect()
    ctx.fake.companies[202] = ("Det nya AB", "556000-0002")
    ctx.approve(202)
    shown = ctx.show()
    assert (shown["status"], shown["kopplad"]["namn"]) == ("kopplad", NAME)
    assert shown["vantar"]["namn"] == "Det nya AB"
    assert ctx.read("companyinformation")["CompanyInformation"]["DatabaseNumber"] == 101
    assert ctx.tool("bekrafta_fortnox", godkand=True)["kopplad"]["namn"] == "Det nya AB"
    assert ctx.read("companyinformation")["CompanyInformation"]["DatabaseNumber"] == 202


def test_a_company_can_be_connected_again(ctx: Ctx) -> None:
    ctx.connect()
    ctx.connect()
    assert ctx.answer["status"] == "kopplad"


def test_a_connection_can_be_removed_and_made_by_another_company(ctx: Ctx) -> None:
    ctx.connect()
    answer = ctx.tool("ta_bort_fortnoxkoppling")
    assert "Fortnox" in answer.pop("i_fortnox")
    assert answer == NOT_CONNECTED
    assert ctx.read() is None and ctx.code == "NOT_CONNECTED"
    other = ctx.other()
    other.connect()
    assert other.answer["status"] == "kopplad"


def test_two_companies_waiting_for_the_same_one_do_not_block_each_other(ctx: Ctx) -> None:
    other = ctx.other()
    ctx.approve()
    other.approve()
    assert other.tool("bekrafta_fortnox", godkand=True)["status"] == "kopplad"
    ctx.tool("bekrafta_fortnox", godkand=True)
    assert ctx.code == "ALREADY_CONNECTED"


def test_a_reader_sees_the_connection_but_cannot_change_it(ctx: Ctx) -> None:
    ctx.connect()
    ctx.approve()
    before = ctx.show()
    ctx.server.role(ctx.tenant, AUDITOR, Role.READER)
    ctx.claude = Claude(ctx.server, ctx.tenant, AUDITOR)
    assert ctx.show() == before
    ctx.tool("bekrafta_fortnox", godkand=True)
    assert ctx.code == "READ_ONLY"
    ctx.tool("ta_bort_fortnoxkoppling")
    assert ctx.code == "READ_ONLY"
    assert ctx.show() == before


def test_claude_is_told_to_show_the_name_and_wait_for_a_yes(ctx: Ctx) -> None:
    tools = {tool.name: tool.description or "" for tool in ctx.claude.tools()}
    assert "sagt ja" in tools["bekrafta_fortnox"]
    assert "namn" in tools["bekrafta_fortnox"]


def test_the_company_that_is_confirmed_is_the_one_that_was_compared(ctx: Ctx) -> None:
    """Even when another one is approved at the same moment."""
    ctx.profile(CompanyForm.AB, NUMBER)
    ctx.approve()
    with ThreadPoolExecutor(1) as pool:
        with tenant_session(ctx.server.db.app, ctx.tenant) as conn:
            conn.execute(
                text(
                    "UPDATE fortnox_connections"
                    " SET fortnox_tenant_id = 202, organisation_number = '556000-0002'"
                )
            )
            confirming = pool.submit(ctx.tool, "bekrafta_fortnox", godkand=True)
            waits = text("SELECT count(*) FROM pg_locks WHERE NOT granted")
            with ctx.server.db.owner.connect() as other:
                until = time.monotonic() + 10
                while not other.execute(waits).scalar_one():
                    assert time.monotonic() < until and not confirming.done()
        confirming.result()
    assert ctx.code == "WRONG_COMPANY"
    assert ctx.show()["kopplad"] is None


# --- The server ---


def test_the_application_starts_without_the_keys(
    db: Database, login_service: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As on a server, where the environment decides."""
    for name in ("FORTNOX_CLIENT_ID", "FORTNOX_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)
    connection.fortnox.cache_clear()
    with running(db, login_service) as server:
        tenant = db.new_tenant()
        server.role(tenant, EMIL, Role.MANAGER)
        claude = Claude(server, tenant)
        assert claude.use("vilket_bolag")["roll"] == "ansvarig"
        with pytest.raises(ToolFailed) as caught:
            claude.change("koppla_fortnox")
    connection.fortnox.cache_clear()
    assert caught.value.problem["code"] == "NOT_CONFIGURED"


def test_the_log_of_requests_does_not_get_the_code(ctx: Ctx) -> None:
    address = "/fortnox/klar?code=engangskod&state=hemligt"
    args = ("127.0.0.1:1", "GET", address, "1.1", 200)
    form = '%s - "%s %s HTTP/%s" %d'
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, form, args, None)
    assert logging.getLogger("uvicorn.access").filter(record)
    assert "GET /fortnox/klar" in record.getMessage()
    assert "engangskod" not in record.getMessage() and "hemligt" not in record.getMessage()


def test_the_keys_reach_the_application_but_are_not_required() -> None:
    compose = (ROOT / "drift/compose.yaml").read_text(encoding="utf-8")
    example = (ROOT / "drift/exempel.env").read_text(encoding="utf-8").splitlines()
    for name in ("FORTNOX_CLIENT_ID", "FORTNOX_CLIENT_SECRET"):
        assert f"{name}: ${{{name}:-}}" in compose
        assert f"{name}=" in example


def test_the_instructions_say_how_to_register_the_application() -> None:
    readme = (ROOT / "drift/README.md").read_text(encoding="utf-8")
    for word in ("/fortnox/klar", "servicekonto", "AGABTEST", "FORTNOX_CLIENT_SECRET", *SCOPES):
        assert word in readme
