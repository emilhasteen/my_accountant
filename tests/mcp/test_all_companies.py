"""Acceptance tests for all calendars at once, bound to specs/mcp/kalender-alla.feature.

Everything goes through the MCP server, as when Claude uses it. The shape of the answers,
where the spec is silent, is fixed here:

* ``visa_alla_kalendrar`` answers ``idag``, ``rader``, ``kalendrar`` and ``utan_kalender``.
  A row is that of ``visa_kalender`` with ``bolag``, and ``nummer`` counts through the list.
  ``kalendrar`` has ``bolag``, ``raknat_fran`` and ``beraknade_rakenskapsar`` for every company
  with a calendar, also when it has no row. ``utan_kalender`` has ``bolag`` and ``saknas``, a
  list of texts that each begin with the name of the fact, or say why there is no calendar.
* Of a reconciliation only ``avstamningar`` is shown, such as "2 av 3 klara".
* Of a case that is linked to an activity only ``nummer`` and ``status`` are shown.
* ``klarmarkera`` answers as in ``mcp/kalender``, with ``bolag`` in every row and the rows in
  the order of the codes.
* Whoever has no role in any company gets ``NOT_A_MEMBER`` with their id, as in one company.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import jwt
import pytest
from conftest import Claude, Database, Login, Server, ToolFailed, running
from httpx2 import Response
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import Tool
from pytest_bdd import given, parsers, scenario, scenarios, then, when
from sqlalchemy import text

from my_accountant.api import members
from my_accountant.api.access import Role
from my_accountant.db.copy import LedgerCopy, Snapshot
from my_accountant.db.session import tenant_session
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.mcp import calendar_tools

scenarios("mcp/kalender-alla.feature")

ALL = "/alla-bolag/mcp"
START = "2027-01-01"
CUSTOM = "Skicka underlag till revisorn"
FACTS: dict[str, object] = {
    "bolagsform": "aktiebolag",
    "rakenskapsarets_sista_manad": 12,
    "bokforingsmetod": "faktureringsmetoden",
    "momsperiod": "kvartal",
    "senarelaggning": "månad",
    "nettoomsattning": "900 000,00",
    "arbetsgivare": False,
    "preliminarskatt": False,
    "eu_handel": False,
    "over_40_mnkr": False,
}

type Row = dict[str, Any]


class LoginForAll(Login):
    """Also hands out tokens for the connection to all companies."""

    def token_for_all(self, subject: str) -> str:
        claims = {
            "iss": self.issuer,
            "sub": subject,
            "aud": f"{self.base_url}{ALL}",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        }
        return jwt.encode(claims, self._key, "RS256", {"kid": "k"})


@dataclass
class ClaudeForAll(Claude):
    """A chat that is connected to all companies of a user."""

    def _ask(self, question: Any) -> Any:
        login = self.server.login
        assert isinstance(login, LoginForAll)

        async def ask() -> Any:
            url = f"{login.base_url}{ALL}"
            async with (
                self.server.http(login.token_for_all(self.subject)) as http,
                Client(streamable_http_client(url, http_client=http)) as client,
            ):
                return await question(client)

        return self.server.portal.call(ask)


@dataclass
class Company:
    server: Server
    tenant: UUID
    name: str
    claude: Claude

    def onboard(self, without: str = "", **facts: object) -> None:
        """Save what is known. A fact that is left out is only known from July."""
        proposal = self.claude.change(
            "foresla_bolagsuppgifter",
            uppgifter=[
                {"uppgift": name, "varde": value}
                | (
                    {}
                    if name == "bolagsform"
                    else {"fran": "2027-07-01" if name == without else START}
                )
                for name, value in (FACTS | facts).items()
            ],
            anledning="Test",
        )
        self.claude.change("godkann_bolagsuppgifter", forslag=proposal["forslag"])

    def rows(self, **dates: str) -> list[Row]:
        return self.claude.use("visa_kalender", **dates)["rader"]

    def add(self, name: str, first: str) -> None:
        self.claude.change("lagg_till_aktivitet", namn=name, forsta_datum=first, intervall="år")

    def own_day(self, day: str) -> None:
        self.claude.change(
            "satt_egen_dag", aktivitet="moms", period="2027-Q1", dag=day, anledning="anstånd"
        )

    def mark(self, row: Row) -> None:
        self.claude.change("klarmarkera", rader=[row["kod"]], klar=True)

    def status(self, activity: str) -> str:
        """That of the first of an activity."""
        rows = self.rows(fran=START, till="2028-12-31")
        return next(row["status"] for row in rows if row["aktivitet"] == activity)


@dataclass
class Ctx:
    server: Server
    emil: str
    all: ClaudeForAll
    companies: dict[str, Company] = field(default_factory=lambda: {})
    answer: dict[str, Any] = field(default_factory=lambda: {})
    before: dict[str, list[Row]] = field(default_factory=lambda: {})
    failure: ToolFailed | None = None
    response: Response | None = None
    instructions: list[str] = field(default_factory=lambda: [])
    tools: list[Tool] = field(default_factory=lambda: [])

    def company(self, letter: str, role: Role = Role.MANAGER) -> Company:
        """A company that Emil has a role in."""
        if letter not in self.companies:
            tenant = self.server.db.new_tenant()
            name = f"Bolaget {letter} {tenant.hex[:6]}"
            with self.server.db.owner.begin() as conn:
                conn.execute(
                    text("UPDATE tenants SET name = :name WHERE tenant_id = :id"),
                    {"name": name, "id": tenant},
                )
            self.server.role(tenant, self.emil, role)
            claude = Claude(self.server, tenant, self.emil)
            self.companies[letter] = Company(self.server, tenant, name, claude)
        return self.companies[letter]

    def onboarded(self, letter: str, **facts: Any) -> Company:
        company = self.company(letter)
        company.onboard(**facts)
        return company

    def remove(self, letter: str) -> None:
        """Take away Emil's role."""
        with self.server.db.owner.begin() as conn:
            tenant, issuer = self.companies[letter].tenant, self.server.login.issuer
            assert members.remove(conn, tenant, issuer, self.emil)

    def today(self, day: str) -> None:
        at = datetime.fromisoformat(f"{day}T21:30:00+00:00")
        self.server.app.dependency_overrides[calendar_tools.now] = lambda: at

    def show(self, **dates: str) -> dict[str, Any]:
        return self.all.use("visa_alla_kalendrar", **dates)

    def mark(self, *rows: Row, done: bool = True) -> dict[str, Any]:
        codes = [row["kod"] for row in rows]
        return self.all.change("klarmarkera", rader=codes, klar=done)

    def refused(self, attempt: Callable[[], object]) -> ToolFailed:
        with pytest.raises(ToolFailed) as caught:
            attempt()
        self.failure = caught.value
        return caught.value

    def post(self, address: str, token: str | None, **headers: str) -> Response:
        async def post() -> Response:
            async with self.server.http(token) as http:
                return await http.post(address, json={}, headers=headers)

        return self.server.portal.call(post)

    def state(self) -> dict[str, list[Row]]:
        """Every calendar, as its own connection shows it."""
        return {
            letter: company.rows(fran=START, till="2028-12-31")
            for letter, company in self.companies.items()
        }


def codes(failure: ToolFailed) -> list[str]:
    return [error["code"] for error in failure.problem["errors"]]


@pytest.fixture(scope="module")
def server(db: Database) -> Iterator[Server]:
    login = LoginForAll()
    with running(db, login) as server:
        yield server
    login.server.shutdown()


@pytest.fixture
def ctx(server: Server) -> Ctx:
    emil = f"login|{uuid4()}"
    ctx = Ctx(server, emil, ClaudeForAll(server, UUID(int=0), emil))
    ctx.today("2027-05-10")
    return ctx


def three_rows(ctx: Ctx) -> list[Row]:
    a, b = ctx.onboarded("A"), ctx.onboarded("B", momsperiod="år")
    a.add("Betala hyran", "2027-05-31")
    b.add(CUSTOM, "2027-05-20")
    rows = ctx.show()["rader"]
    assert [(row["nummer"], row["bolag"], row["aktivitet"]) for row in rows] == [
        (1, a.name, "moms"),
        (2, b.name, CUSTOM),
        (3, a.name, "Betala hyran"),
    ]
    return rows


# --- Scenarios ---


@given("att Emil har en roll i tenant A och tenant B")
def _(ctx: Ctx) -> None:
    ctx.onboarded("A")
    ctx.onboarded("B")


@given(parsers.parse('att momsen för "{period}" är försenad i tenant B'))
def _(ctx: Ctx, period: str) -> None:
    [row] = ctx.companies["A"].rows()
    assert row["period"] == period
    ctx.companies["A"].mark(row)


@given("att Emil har en roll i tenant A men inte i tenant C")
def _(ctx: Ctx) -> None:
    ctx.onboarded("A")
    ctx.onboarded("C")
    ctx.remove("C")


@given("att Emils roll i tenant B har tagits bort")
def _(ctx: Ctx) -> None:
    a, b = ctx.onboarded("A"), ctx.onboarded("B")
    assert {row["bolag"] for row in ctx.show()["rader"]} == {a.name, b.name}
    ctx.remove("B")


@given("att tenant B saknar momsperiod")
def _(ctx: Ctx) -> None:
    ctx.onboarded("A")
    ctx.onboarded("B", without="momsperiod")


@given(parsers.parse('att tenant A har den egna aktiviteten "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.onboarded("A").add(name, "2027-05-20")


@given(parsers.parse('att tenant B har en egen dag för momsen "{period}"'))
def _(ctx: Ctx, period: str) -> None:
    assert period == "2027-Q1"
    ctx.onboarded("B").own_day("2027-06-14")


@given("en inloggning för alla bolag")
@given("en inloggning för tenant A")
def _(ctx: Ctx) -> None:
    ctx.onboarded("A")


@given("en visad lista där rad 1 och 3 hör till tenant A och rad 2 till tenant B")
def _(ctx: Ctx) -> None:
    ctx.answer = {"rader": three_rows(ctx)}


@given("att rad 2 i den visade listan har klarmarkerats för tenant B")
def _(ctx: Ctx) -> None:
    ctx.answer = {"rader": three_rows(ctx)}
    ctx.before = ctx.state()
    ctx.mark(ctx.answer["rader"][1])
    assert ctx.companies["B"].status(CUSTOM) == "klar"


@given("att Emil är ansvarig i tenant A men läsare i tenant B")
def _(ctx: Ctx) -> None:
    ctx.answer = {"rader": three_rows(ctx)}
    ctx.server.role(ctx.companies["B"].tenant, ctx.emil, Role.READER)
    ctx.before = ctx.state()


@given("koden för en aktivitet i tenant C, där Emil inte har någon roll")
def _(ctx: Ctx) -> None:
    ctx.onboarded("A")
    ctx.answer = {"rader": ctx.onboarded("C").rows()}
    ctx.remove("C")


@given("instruktionerna från tenant A:s anslutning och från anslutningen för alla bolag")
def _(ctx: Ctx) -> None:
    ctx.instructions = [ctx.company("A").claude.instructions(), ctx.all.instructions()]


@when(parsers.parse('alla kalendrar visas den "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.today(day)
    ctx.answer = ctx.show()


@when("alla kalendrar visas")
@when("alla kalendrar visas med samma inloggning som tidigare")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.show()


@when("den används på tenant A:s adress")
def _(ctx: Ctx) -> None:
    login = ctx.server.login
    assert isinstance(login, LoginForAll)
    ctx.response = ctx.post(
        f"/bolag/{ctx.companies['A'].tenant}/mcp", login.token_for_all(ctx.emil)
    )


@when("den används på adressen för alla bolag")
def _(ctx: Ctx) -> None:
    ctx.response = ctx.post(ALL, ctx.server.login.token(ctx.companies["A"].tenant, ctx.emil))


@when("raderna 1, 2 och 3 markeras som klara")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.mark(*ctx.answer["rader"])


@when("rad 2 markeras som inte klar")
def _(ctx: Ctx) -> None:
    ctx.mark(ctx.answer["rader"][1], done=False)


@when("en rad för tenant A och en för tenant B markeras som klara")
def _(ctx: Ctx) -> None:
    ctx.refused(lambda: ctx.mark(*ctx.answer["rader"][:2]))


@when("den markeras som klar")
def _(ctx: Ctx) -> None:
    ctx.refused(lambda: ctx.mark(ctx.answer["rader"][0]))


@when("verktygen listas")
def _(ctx: Ctx) -> None:
    ctx.tools = ctx.all.tools()


@when("de läses")
def _(ctx: Ctx) -> None:
    assert all(ctx.instructions)


@then(parsers.parse('står tenant B:s moms för "{period}" först'))
def _(ctx: Ctx, period: str) -> None:
    first = ctx.answer["rader"][0]
    assert (first["bolag"], first["aktivitet"]) == (ctx.companies["B"].name, "moms")
    assert (first["period"], first["status"]) == (period, "försenad")


@then("varje rad anger bolagets namn")
def _(ctx: Ctx) -> None:
    names = {company.name for company in ctx.companies.values()}
    assert {row["bolag"] for row in ctx.answer["rader"]} == names


@then("finns varken tenant C:s namn eller dess frister i svaret")
def _(ctx: Ctx) -> None:
    assert ctx.companies["C"].name not in str(ctx.answer)
    assert {row["bolag"] for row in ctx.answer["rader"]} == {ctx.companies["A"].name}


@then("finns tenant B inte i svaret")
def _(ctx: Ctx) -> None:
    assert ctx.companies["B"].name not in str(ctx.answer)
    assert ctx.companies["A"].name in str(ctx.answer)


@then("visas tenant A:s frister")
def _(ctx: Ctx) -> None:
    name = ctx.companies["A"].name
    assert [(r["bolag"], r["aktivitet"]) for r in ctx.answer["rader"]] == [(name, "moms")]


@then(parsers.parse('tenant B står under "{place}" med uppgiften som saknas'))
def _(ctx: Ctx, place: str) -> None:
    [without] = ctx.answer[place]
    assert without["bolag"] == ctx.companies["B"].name
    [missing] = without["saknas"]
    assert missing.startswith("momsperiod")


@then("finns båda i listan, momsen på den egna dagen med lagens dag bredvid")
def _(ctx: Ctx) -> None:
    a, b = ctx.companies["A"].name, ctx.companies["B"].name
    rows = {(row["bolag"], row["aktivitet"]): row for row in ctx.answer["rader"]}
    assert rows[a, CUSTOM]["sista_dag"] == "2027-05-20"
    vat = rows[b, "moms"]
    assert (vat["sista_dag"], vat["ordinarie_dag"]) == ("2027-06-14", "2027-05-12")


@then("nekas anropet")
def _(ctx: Ctx) -> None:
    assert ctx.response is not None and ctx.response.status_code == 401


@then("är de tre klara i sina egna bolags kalendrar")
def _(ctx: Ctx) -> None:
    a, b = ctx.companies["A"], ctx.companies["B"]
    assert [a.status("moms"), b.status(CUSTOM), a.status("Betala hyran")] == ["klar"] * 3


@then("svaret anger bolag, aktivitet och period för varje rad")
def _(ctx: Ctx) -> None:
    a, b = ctx.companies["A"].name, ctx.companies["B"].name
    assert [(r["bolag"], r["aktivitet"], r["period"]) for r in ctx.answer["andrade"]] == [
        (a, "moms", "2027-Q1"),
        (b, CUSTOM, "2027-05"),
        (a, "Betala hyran", "2027-05"),
    ]
    assert ctx.answer["oforandrade"] == []


@then("har aktiviteten i tenant B den status den hade före")
def _(ctx: Ctx) -> None:
    assert ctx.state() == ctx.before


@then("ändras ingen av dem och svaret säger att Emil bara kan läsa i tenant B")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert ctx.failure.problem["code"] == "READ_ONLY"
    assert ctx.companies["B"].name in ctx.failure.problem["detail"]
    assert ctx.companies["A"].name not in ctx.failure.problem["detail"]
    assert ctx.state() == ctx.before


@then("säger svaret att koden inte finns, utan att nämna tenant C")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert codes(ctx.failure) == ["UNKNOWN_ROW"]
    assert ctx.companies["C"].name not in str(ctx.failure)


@then(parsers.parse('finns "{first}" och "{second}"'))
def _(ctx: Ctx, first: str, second: str) -> None:
    tools = {tool.name: tool for tool in ctx.tools}
    assert {first, second} <= set(tools)
    for name, writes in ((first, False), (second, True)):
        annotations = tools[name].annotations
        assert annotations is not None and annotations.read_only_hint != writes
        assert ("anrop_id" in tools[name].input_schema["properties"]) == writes


@then("inget verktyg läser eller ändrar något annat än kalendern i ett befintligt bolag")
def _(ctx: Ctx) -> None:
    of_one_company = {tool.name for tool in ctx.companies["A"].claude.tools()}
    assert {tool.name for tool in ctx.tools} & of_one_company == {"klarmarkera"}
    for tool in ctx.tools:
        names = tool.input_schema.get("properties", {})
        assert not [name for name in names if "tenant" in name or "bolag" in name], tool.name


@then("säger de att båda kan vara på samtidigt")
def _(ctx: Ctx) -> None:
    for instructions in ctx.instructions:
        assert "Alla bolag" in instructions
        assert "samtidigt" in instructions


@then("att bokföring och ärenden bara gäller tenant A")
def _(ctx: Ctx) -> None:
    one, every = ctx.instructions
    assert "bokföring och ärenden gäller alltid det här bolaget" in one.lower()
    assert "bokföring och ärenden gäller alltid bolaget" in every.lower()


# --- The list ---


@pytest.mark.parametrize(
    "dates", [{}, {"till": "2027-12-31"}, {"fran": START, "till": "2028-12-31"}]
)
def test_the_list_is_the_sum_of_the_calendars(ctx: Ctx, dates: dict[str, str]) -> None:
    ctx.onboarded("A", arbetsgivare=True).add(CUSTOM, "2027-03-31")
    ctx.onboarded("B", bolagsform="enskild firma", momsperiod="månad")
    ctx.onboarded("C", momsperiod="inte momsregistrerat")
    ctx.companies["A"].mark(ctx.companies["A"].rows()[0])
    rows = ctx.show(**dates)["rader"]
    assert [row["nummer"] for row in rows] == list(range(1, len(rows) + 1))
    for company in ctx.companies.values():
        own = [{**row, "nummer": 0} for row in company.rows(**dates)]
        found = [
            {name: value for name, value in row.items() if name != "bolag"} | {"nummer": 0}
            for row in rows
            if row["bolag"] == company.name
        ]
        assert found == own
    order = [(row["status"] != "försenad", row["sista_dag"]) for row in rows]
    assert order == sorted(order)


def test_every_company_is_accounted_for(ctx: Ctx) -> None:
    a = ctx.onboarded("A", momsperiod="inte momsregistrerat")
    new = ctx.company("B")
    answer = ctx.show()
    assert (answer["idag"], answer["rader"]) == ("2027-05-10", [])
    assert [(c["bolag"], c["raknat_fran"]) for c in answer["kalendrar"]] == [(a.name, START)]
    [without] = answer["utan_kalender"]
    assert without["bolag"] == new.name
    assert {text.partition(":")[0] for text in without["saknas"]} == set(FACTS)


def test_computed_years_are_named_per_company(ctx: Ctx) -> None:
    ctx.onboarded("A")
    [calendar] = ctx.show()["kalendrar"]
    assert calendar["beraknade_rakenskapsar"] == ["2027-01-01–2027-12-31"]


def test_a_company_without_rules_does_not_stop_the_others(ctx: Ctx) -> None:
    a, b = ctx.onboarded("A"), ctx.onboarded("B")
    ceased = FinancialYear(
        date(2025, 7, 1), date(2026, 5, 31), CompanyForm.AB, YearDeviation.CEASED
    )
    snapshot = Snapshot((ceased,), None, (), datetime(2027, 1, 1, tzinfo=UTC), False)
    with tenant_session(ctx.server.db.sync, b.tenant) as conn:
        LedgerCopy(conn).save(snapshot)
    answer = ctx.show()
    assert [row["bolag"] for row in answer["rader"]] == [a.name]
    [without] = answer["utan_kalender"]
    assert without["bolag"] == b.name
    assert "regelpaket" in without["saknas"][0]
    assert len(ctx.mark(*answer["rader"])["andrade"]) == 1


def test_what_a_case_is_about_stays_in_its_company(ctx: Ctx) -> None:
    a = ctx.onboarded("A")
    passage = "Kvittot för hotellet i Malmö saknas."
    text_id = a.claude.change("lagg_in_text", text=passage)["text_id"]
    draft = {"titel": "Kvitto från hotellet", "kallstycken": [{"fran": passage}]}
    a.claude.change("dela_upp", text_id=text_id, arenden=[draft])
    a.claude.change("koppla_arende", aktivitet="moms", period="2027-Q1", arende=1)
    [row] = ctx.show()["rader"]
    [marked] = ctx.mark(row)["andrade"]
    assert row["arenden"] == marked["arenden"] == [{"nummer": 1, "status": "öppet"}]


def test_impossible_dates_are_refused(ctx: Ctx) -> None:
    ctx.onboarded("A")
    failure = ctx.refused(lambda: ctx.show(fran="2027-06-01", till="2027-05-01"))
    assert codes(failure) == ["INVALID_DATE"]


def test_whoever_has_no_role_gets_to_know_their_id(ctx: Ctx) -> None:
    for attempt in (ctx.show, lambda: ctx.mark({"kod": "ZZZZZZ"})):
        failure = ctx.refused(attempt)
        assert failure.problem["code"] == "NOT_A_MEMBER"
        assert ctx.emil in failure.problem["detail"]


def test_a_reader_sees_the_list(ctx: Ctx) -> None:
    a = ctx.onboarded("A")
    ctx.server.role(a.tenant, ctx.emil, Role.READER)
    assert [row["bolag"] for row in ctx.show()["rader"]] == [a.name]


# --- Marks ---


def test_only_the_given_rows_are_changed(ctx: Ctx) -> None:
    rows = three_rows(ctx)
    ctx.mark(rows[2], rows[1])
    changed = {rows[1]["kod"], rows[2]["kod"]}
    done = {row["kod"] for own in ctx.state().values() for row in own if "klar" in row}
    assert done == changed


def test_what_was_already_done_is_said(ctx: Ctx) -> None:
    rows = three_rows(ctx)
    ctx.mark(rows[1])
    answer = ctx.mark(*rows)
    assert [row["kod"] for row in answer["andrade"]] == [rows[0]["kod"], rows[2]["kod"]]
    assert [row["kod"] for row in answer["oforandrade"]] == [rows[1]["kod"]]


def test_an_unknown_code_changes_nothing_anywhere(ctx: Ctx) -> None:
    rows = three_rows(ctx)
    before = ctx.state()
    failure = ctx.refused(lambda: ctx.mark(*rows, {"kod": "ZZZZZZ"}))
    [error] = failure.problem["errors"]
    assert error["code"] == "UNKNOWN_ROW"
    assert "ZZZZZZ" in error["message"]
    assert ctx.state() == before


def test_a_mark_that_was_interrupted_can_be_sent_again(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = three_rows(ctx)
    arguments = {"rader": [row["kod"] for row in rows], "klar": True, "anrop_id": "a-1"}
    mark = calendar_tools.CompanyCalendar.mark
    calls: list[int] = []

    def broken(self: Any, *arguments: Any, **more: Any) -> Any:
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("avbrott")
        return mark(self, *arguments, **more)

    monkeypatch.setattr(calendar_tools.CompanyCalendar, "mark", broken)
    ctx.refused(lambda: ctx.all.use("klarmarkera", **arguments))
    done = [row for own in ctx.state().values() for row in own if "klar" in row]
    assert 0 < len(done) < 3
    answers = [ctx.all.use("klarmarkera", **arguments) for _ in range(2)]
    assert [row["kod"] for row in answers[0]["andrade"]] == arguments["rader"]
    assert answers[0] == answers[1]
    assert len(calls) == 3  # The company that was done is not done again.


def test_a_refusal_says_if_something_was_changed_before_it(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = three_rows(ctx)[:2]
    arguments = {"rader": [row["kod"] for row in rows], "klar": True, "anrop_id": "a-1"}
    mark = calendar_tools.CompanyCalendar.mark
    calls: list[int] = []

    def broken(self: Any, *arguments: Any, **more: Any) -> Any:
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("avbrott")
        return mark(self, *arguments, **more)

    monkeypatch.setattr(calendar_tools.CompanyCalendar, "mark", broken)
    ctx.refused(lambda: ctx.all.use("klarmarkera", **arguments))
    state = ctx.state()
    [left] = [c for c, own in state.items() if not any("klar" in row for row in own)]
    ctx.server.role(ctx.companies[left].tenant, ctx.emil, Role.READER)
    for call_id, partly in (("a-1", True), ("a-2", False)):
        again = arguments | {"anrop_id": call_id}
        failure = ctx.refused(lambda again=again: ctx.all.use("klarmarkera", **again))
        assert failure.problem["code"] == "READ_ONLY"
        assert ("kan ha ändrats" in failure.problem["detail"]) == partly
        assert ("Inget är ändrat" in failure.problem["detail"]) != partly
    assert ctx.state() == state


def test_a_call_id_is_good_for_one_change(ctx: Ctx) -> None:
    rows = three_rows(ctx)
    ctx.all.use("klarmarkera", rader=[rows[0]["kod"]], klar=True, anrop_id="a-1")
    before = ctx.state()
    failure = ctx.refused(
        lambda: ctx.all.use("klarmarkera", rader=[rows[1]["kod"]], klar=True, anrop_id="a-1")
    )
    assert failure.problem["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert ctx.state() == before


# --- The connection ---


def test_the_login_is_found_without_a_token(ctx: Ctx) -> None:
    where = f"/.well-known/oauth-protected-resource{ALL}"
    response = ctx.post(ALL, None)
    assert response.status_code == 401
    assert f"{ctx.server.login.base_url}{where}" in response.headers["www-authenticate"]

    async def metadata() -> Response:
        async with ctx.server.http(None) as http:
            return await http.get(where)

    answer = ctx.server.portal.call(metadata).json()
    assert answer["resource"] == f"{ctx.server.login.base_url}{ALL}"
    assert answer["authorization_servers"] == [ctx.server.login.issuer]


def test_the_endpoints_need_the_same_login(ctx: Ctx) -> None:
    """The tools go through the API, which must not be open to another token."""
    token = ctx.server.login.token(ctx.onboarded("A").tenant, ctx.emil)

    async def ask(token: str | None) -> int:
        async with ctx.server.http(token) as http:
            return (await http.get("/alla-bolag/api/kalender")).status_code

    assert [ctx.server.portal.call(ask, each) for each in (None, token)] == [401, 401]


def test_a_web_page_cannot_use_the_connection(ctx: Ctx) -> None:
    login = ctx.server.login
    assert isinstance(login, LoginForAll)
    token = login.token_for_all(ctx.emil)
    assert ctx.post(ALL, token, Origin="https://evil.example").status_code == 403


def test_a_user_reads_only_their_own_roles_in_the_database(ctx: Ctx) -> None:
    a, c = ctx.company("A"), ctx.company("C")
    ctx.server.role(c.tenant, "login|någon annan", Role.MANAGER)
    ctx.remove("C")
    with ctx.server.db.app.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM members")).scalar_one() == 0
        conn.execute(
            text(
                "SELECT set_config('app.issuer', :issuer, true),"
                " set_config('app.subject', :subject, true)"
            ),
            {"issuer": ctx.server.login.issuer, "subject": ctx.emil},
        )
        found = conn.execute(text("SELECT tenant_id, subject FROM members")).all()
        assert [tuple(row) for row in found] == [(a.tenant, ctx.emil)]
        assert conn.execute(text("SELECT count(*) FROM tenants")).scalar_one() == 0


def test_the_tools_say_which_list_the_numbers_are_for(ctx: Ctx) -> None:
    tools = {tool.name: tool.description or "" for tool in ctx.all.tools()}
    assert "tabell" in tools["visa_alla_kalendrar"] and "Bolag" in tools["visa_alla_kalendrar"]
    assert "senast" in tools["klarmarkera"] and "ångra" in tools["klarmarkera"].lower()


# --- The reconciliation in the calendar ---


@scenario("mcp/avstamning-i-kalendern.feature", "Listan för alla bolag visar inga saldon")
def test_reconciliation_shows_no_balances() -> None: ...


@given(parsers.parse('ett bolag med en avvikelse på "{difference}" för januari'))
def _(ctx: Ctx, difference: str) -> None:
    ctx.today("2027-02-10")
    company = ctx.onboarded("A")
    company.claude.change(
        "satt_avstamningskonto",
        typ="bank",
        namn="Sparkontot",
        konton=["1940"],
        intervall="månad",
        fran=START,
    )
    for source, balance in (("bank", difference), ("bokföring", "0,00")):
        company.claude.change(
            "lagg_in_kontoutdrag",
            konto="1940",
            kalla=source,
            fran=START,
            till="2027-01-31",
            ingaende=balance,
            utgaende=balance,
            rader=[],
            valuta="SEK",
            filnamn="fil.pdf",
        )
    [found] = company.claude.use("visa_avstamning", period="2027-01")["rader"]
    assert found["avvikelse"] == difference


def reconciles(company: Company) -> None:
    """Something to approve for January."""
    company.claude.change(
        "satt_avstamningskonto",
        typ="bank",
        namn="Sparkontot",
        konton=["1940"],
        intervall="månad",
        fran=START,
    )
    for source in ("bank", "bokföring"):
        company.claude.change(
            "lagg_in_kontoutdrag",
            konto="1940",
            kalla=source,
            fran=START,
            till="2027-01-31",
            ingaende="0,00",
            utgaende="0,00",
            rader=[],
            valuta="SEK",
            filnamn="fil.pdf",
        )


def approve(company: Company) -> None:
    [found] = company.claude.use("visa_avstamning", period="2027-01")["rader"]
    company.claude.change(
        "godkann_avstamning", period="2027-01", koder=[found["kod"]], godkand=True
    )


@given("att momsen i tenant A är klarmarkerad och avstämningen i tenant B är godkänd")
def _(ctx: Ctx) -> None:
    ctx.today("2027-02-10")
    a, b = ctx.onboarded("A"), ctx.onboarded("B")
    reconciles(b)
    approve(b)
    a.mark(next(row for row in a.rows(till="2027-06-30") if row["aktivitet"] == "moms"))


@when("båda raderna ångras i samma anrop")
def _(ctx: Ctx) -> None:
    rows = ctx.show(fran=START, till="2027-06-30")["rader"]
    both = [row for row in rows if row["status"] == "klar"]
    assert [row["aktivitet"] for row in both] == ["avstämning", "moms"]
    # Tenant A first, since the companies are changed in the order of the codes.
    ctx.refused(lambda: ctx.mark(*reversed(both), done=False))


@then(parsers.parse('nekas det med felet "{code}" för tenant B och båda är fortfarande klara'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None
    assert codes(ctx.failure) == [code]
    detail = ctx.failure.problem["detail"]
    assert ctx.companies["B"].name in detail and "Inget är ändrat" in detail
    assert ctx.companies["A"].status("moms") == "klar"
    assert ctx.companies["B"].status("avstämning") == "klar"


@when("kalendern för alla bolag visas")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.show()


@then("visas hur många avstämningar som är klara men inget belopp och inget konto")
def _(ctx: Ctx) -> None:
    [row] = [
        r for r in ctx.answer["rader"] if (r["aktivitet"], r["period"]) == ("avstämning", "2027-01")
    ]
    assert row["avstamningar"] == "0 av 1 klara"
    marked = ctx.mark(row)
    for answer in (ctx.answer, marked):
        said = json.dumps(answer, ensure_ascii=False)
        assert not [word for word in ("1 250", "1940", "Sparkontot", "aterstar") if word in said]


def test_what_was_undone_before_an_approval_can_be_sent_again(ctx: Ctx) -> None:
    ctx.today("2027-02-10")
    a, b = ctx.onboarded("A"), ctx.onboarded("B")
    reconciles(b)
    shown = ctx.show(fran=START, till="2027-06-30")["rader"]
    vat = next(row for row in shown if (row["bolag"], row["aktivitet"]) == (a.name, "moms"))
    reconciliation = next(row for row in shown if row["aktivitet"] == "avstämning")
    ctx.mark(vat, reconciliation)
    call = {"rader": [vat["kod"], reconciliation["kod"]], "klar": False, "anrop_id": "samma"}
    first = ctx.all.use("klarmarkera", **call)
    assert len(first["andrade"]) == 2
    approve(b)
    assert ctx.all.use("klarmarkera", **call) == first
