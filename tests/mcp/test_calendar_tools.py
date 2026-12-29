"""Acceptance tests for the calendar of a company, bound to specs/mcp/kalender.feature.

The reconciliation in it is bound to specs/mcp/avstamning-i-kalendern.feature.

Everything goes through the MCP server, as when Claude uses it. The time comes from the
dependency ``calendar_tools.now``, which the tests replace.

The spec names the tools, the parameters and what they do. The shape around them, where the
spec is silent, is fixed here:

* ``visa_kalender`` answers ``idag``, ``raknat_fran``, ``rader`` and ``beraknade_rakenskapsar``.
  A row has ``nummer``, ``kod``, ``aktivitet``, ``period``, ``sista_dag``, ``status`` and
  ``regel`` (None for the company's own). ``sista_dag`` is the day that applies. Only with an own
  day are there ``ordinarie_dag`` (the day of the law) and ``anledning``, only when done
  ``klar`` (``vem``, ``nar``), and only with cases ``arenden`` (``nummer``, ``titel``, ``status``).
* ``fran`` and ``till`` show exactly those days. With only ``till``, the rest is as without dates.
* The calendar begins on the first day of the profile, ``raknat_fran``. A period that ended
  before it is not shown, and nothing of the company's own can begin before it.
* ``klarmarkera`` answers ``andrade`` and ``oforandrade``, rows without ``nummer``, in the
  order of the codes. A row with open cases still has them in ``arenden``.
* ``lagg_till_aktivitet``, ``andra_aktivitet`` and ``avsluta_aktivitet`` answer ``aktivitet``
  and ``kommande``, the next days, at most three.
* ``satt_egen_dag`` and ``koppla_arende`` answer the row, without ``nummer``.
* An activity is pointed out by the name that the calendar shows. Names are unique in a company.
* "avstämning" is one row for each month. ``avstamningar`` says how many of its accounts are
  approved, such as "2 av 3 klara". In the company's own calendar ``aterstar`` has ``namn``,
  ``konton`` and ``status`` for the others. The last approval is the mark, ``klar``.
* VAT has ``ej_avstamda``, the months that have ended and are not approved, if there are any.
* What is refused has a code in ``errors``. What does not exist is ``NOT_FOUND``.
"""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from uuid import UUID

import pytest
from conftest import AUDITOR, EMIL, Claude, Database, Login, Server, ToolFailed, running
from mcp.types import Tool
from pytest_bdd import given, parsers, scenario, scenarios, then, when

from my_accountant.api.access import Role
from my_accountant.db.copy import LedgerCopy, Snapshot
from my_accountant.db.session import tenant_session
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.mcp import calendar_tools

scenarios("mcp/kalender.feature")
RECONCILIATION = "mcp/avstamning-i-kalendern.feature"

TOOLS = {
    "visa_kalender",
    "klarmarkera",
    "lagg_till_aktivitet",
    "andra_aktivitet",
    "satt_egen_dag",
    "koppla_arende",
    "avsluta_aktivitet",
}
START = "2027-01-01"
CUSTOM = "Skicka underlag till revisorn"
FACTS: dict[str, object] = {
    "bolagsform": "aktiebolag",
    "organisationsnummer": "556000-0001",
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


def fact(name: str, value: object, start: str = START) -> dict[str, object]:
    fixed = name in {"bolagsform", "organisationsnummer"}
    return {"uppgift": name, "varde": value} | ({} if fixed else {"fran": start})


def key(row: Row) -> tuple[str, str]:
    return row["aktivitet"], row["period"]


@dataclass
class Company:
    """A company with a chat of its own."""

    server: Server
    tenant: UUID
    claude: Claude

    def know(self, *facts: dict[str, object]) -> None:
        """Save facts about the company, as the onboarding does."""
        proposal = self.claude.change(
            "foresla_bolagsuppgifter", uppgifter=list(facts), anledning="Test"
        )
        self.claude.change("godkann_bolagsuppgifter", forslag=proposal["forslag"])

    def onboard(self, start: str = START, **facts: object) -> None:
        self.know(*(fact(name, value, start) for name, value in (FACTS | facts).items()))

    def today(self, day: str) -> None:
        # Shortly before midnight in Sweden, which is still the same day.
        at = datetime.fromisoformat(f"{day}T21:30:00+00:00")
        self.server.app.dependency_overrides[calendar_tools.now] = lambda: at

    def show(self, **dates: str) -> dict[str, Any]:
        return self.claude.use("visa_kalender", **dates)

    def rows(self, **dates: str) -> list[Row]:
        return self.show(**dates)["rader"]

    def row(self, activity: str, period: str, **dates: str) -> Row:
        dates = dates or {"fran": START, "till": "2028-12-31"}
        [row] = [row for row in self.rows(**dates) if key(row) == (activity, period)]
        return row

    def mark(self, *rows: Row, done: bool = True) -> dict[str, Any]:
        codes = [row["kod"] for row in rows]
        return self.claude.change("klarmarkera", rader=codes, klar=done)

    def add(self, name: str = CUSTOM, first: str = "2027-01-31", **more: str) -> dict[str, Any]:
        arguments = {"intervall": "månad"} | more
        return self.claude.change("lagg_till_aktivitet", namn=name, forsta_datum=first, **arguments)

    def edit(self, name: str, start: str, **changes: str) -> dict[str, Any]:
        return self.claude.change("andra_aktivitet", aktivitet=name, fran=start, **changes)

    def end(self, name: str, start: str) -> dict[str, Any]:
        return self.claude.change("avsluta_aktivitet", aktivitet=name, fran=start)

    def own_day(self, day: str | None, activity: str = "moms", period: str = "2027-Q1") -> Row:
        arguments = {"aktivitet": activity, "period": period, "anledning": "beviljat anstånd"}
        return self.claude.change("satt_egen_dag", dag=day, **arguments)

    def link(self, case: int, activity: str = "moms", period: str = "2027-Q1") -> Row:
        return self.claude.change("koppla_arende", aktivitet=activity, period=period, arende=case)

    def cases(self, count: int = 1) -> None:
        """Cases with the numbers from 1."""
        passage = "Kvittot för hotellet i Malmö saknas."
        text_id = self.claude.change("lagg_in_text", text=passage)["text_id"]
        draft = {"titel": "Kvitto från hotellet", "kallstycken": [{"fran": passage}]}
        self.claude.change("dela_upp", text_id=text_id, arenden=[draft] * count)

    def days(self, activity: str, till: str = "2027-12-31") -> list[str]:
        rows = self.rows(fran=START, till=till)
        return sorted(row["sista_dag"] for row in rows if row["aktivitet"] == activity)

    def reconciles(self, *accounts: str, start: str = START, interval: str = "månad") -> None:
        for account in accounts:
            self.claude.change(
                "satt_avstamningskonto",
                typ="bank",
                namn=f"Bank {account}",
                konton=[account],
                intervall=interval,
                fran=start,
            )

    def read_in(self, account: str, source: str, month: str = "2027-01", at: str = "0,00") -> None:
        """A month when nothing happened, with a balance."""
        last = monthrange(int(month[:4]), int(month[5:]))[1]
        self.claude.change(
            "lagg_in_kontoutdrag",
            konto=account,
            kalla=source,
            fran=f"{month}-01",
            till=f"{month}-{last}",
            ingaende=at,
            utgaende=at,
            rader=[],
            valuta="SEK",
            filnamn="fil.pdf",
        )

    def reconciliation(self, account: str, month: str = "2027-01") -> Row:
        found = self.claude.use("visa_avstamning", period=month, konto=account)["rader"]
        return found[0]

    def approve(self, account: str, month: str = "2027-01", approved: bool = True) -> None:
        if approved:
            self.read_in(account, "bank", month)
            self.read_in(account, "bokföring", month)
        code = self.reconciliation(account, month)["kod"]
        self.claude.change("godkann_avstamning", period=month, koder=[code], godkand=approved)

    def fetch_years(self, *years: FinancialYear) -> None:
        snapshot = Snapshot(years, None, (), datetime(2027, 1, 1, tzinfo=UTC), False)
        with tenant_session(self.server.db.sync, self.tenant) as conn:
            LedgerCopy(conn).save(snapshot)


@dataclass
class Ctx:
    a: Company
    b: Company
    shown: list[Row] = field(default_factory=lambda: [])
    before: list[Row] = field(default_factory=lambda: [])
    answer: dict[str, Any] = field(default_factory=lambda: {})
    failure: ToolFailed | None = None
    tools: list[Tool] = field(default_factory=lambda: [])


def new_company(server: Server) -> Company:
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    return Company(server, tenant, Claude(server, tenant))


def codes(failure: ToolFailed) -> list[str]:
    return [error["code"] for error in failure.problem["errors"]]


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        yield server


@pytest.fixture
def a(server: Server) -> Company:
    """A limited company that reports VAT every quarter, and has nothing else every month."""
    company = new_company(server)
    company.onboard()
    company.today("2027-05-10")
    return company


@pytest.fixture
def b(server: Server) -> Company:
    company = new_company(server)
    company.onboard()
    return company


@pytest.fixture
def ctx(a: Company, b: Company) -> Ctx:
    return Ctx(a, b)


def five_rows(company: Company) -> list[Row]:
    company.add(first="2027-05-31")
    rows = company.rows(fran="2027-05-10", till="2027-08-20")
    assert [key(row) for row in rows] == [
        ("moms", "2027-Q1"),
        (CUSTOM, "2027-05"),
        (CUSTOM, "2027-06"),
        (CUSTOM, "2027-07"),
        ("moms", "2027-Q2"),
    ]
    return rows


def five_again(company: Company) -> list[Row]:
    return company.rows(fran="2027-05-10", till="2027-08-20")


# --- Scenarios ---


@given(parsers.parse('en session för tenant A där momsen för "{period}" inte är markerad som klar'))
@given(parsers.parse('en session för tenant A med momsen för "{period}" senast "2027-05-12"'))
def _(ctx: Ctx, period: str) -> None:
    row = ctx.a.row("moms", period)
    assert (row["status"], row["sista_dag"]) == ("kommande", "2027-05-12")


@given("en session för tenant A")
@given("en session för tenant A med kvartalsmoms")
def _(ctx: Ctx) -> None:
    pass


@given(parsers.parse('att tenant A har markerat momsen för "{period}" som klar'))
@when(parsers.parse('momsen för "{period}" markeras som klar'))
def _(ctx: Ctx, period: str) -> None:
    ctx.a.mark(ctx.a.row("moms", period))


@given("en visad lista för tenant A med fem rader")
def _(ctx: Ctx) -> None:
    ctx.shown = five_rows(ctx.a)


@given("att raderna 1, 2 och 3 i en visad lista är klarmarkerade")
def _(ctx: Ctx) -> None:
    ctx.shown = five_rows(ctx.a)
    ctx.a.mark(*ctx.shown[:3])


@given(parsers.parse('en visad lista där rad 2 är momsen för "{period}"'))
def _(ctx: Ctx, period: str) -> None:
    ctx.a.add("Betala hyran", "2027-05-11")
    ctx.shown = ctx.a.rows()
    assert key(ctx.shown[1]) == ("moms", period)


@given("att en ny aktivitet sedan har hamnat före den i kalendern")
def _(ctx: Ctx) -> None:
    ctx.a.add(first="2027-05-10")
    assert key(ctx.a.rows()[1]) == ("Betala hyran", "2027-05")


@given("en lista som visats för tenant B")
def _(ctx: Ctx) -> None:
    ctx.shown = ctx.b.rows()


@given(parsers.parse('att tenant A har lagt till "{name}" varje månad'))
def _(ctx: Ctx, name: str) -> None:
    ctx.a.add(name)


@given(parsers.parse('att tenant A har "{name}" varje månad från "{first}"'))
def _(ctx: Ctx, name: str, first: str) -> None:
    ctx.a.add(name, first)


@given(parsers.parse('att momsen för "{period}" har en egen dag i tenant A'))
def _(ctx: Ctx, period: str) -> None:
    ctx.a.own_day("2027-06-14", period=period)


@given("att tenant A är arbetsgivare")
def _(ctx: Ctx) -> None:
    ctx.a.know(fact("arbetsgivare", True))


@given("en session för ett momsregistrerat bolag utan angiven momsperiod")
def _(ctx: Ctx, server: Server) -> None:
    # Known from July, but not for the first half of the year.
    ctx.a = new_company(server)
    known = {name: value for name, value in FACTS.items() if name != "momsperiod"}
    ctx.a.know(
        *(fact(name, value) for name, value in known.items()),
        fact("momsperiod", "kvartal", "2027-07-01"),
    )


@given("listan över MCP-verktyg")
def _(ctx: Ctx) -> None:
    ctx.tools = ctx.a.claude.tools()


@given(parsers.parse("ett öppet ärende med nummer {number:d} i tenant A"))
def _(ctx: Ctx, number: int) -> None:
    ctx.a.cases(number)


@given("momsdeklarationen för oktober i kalendern för tenant A")
def _(ctx: Ctx) -> None:
    ctx.a.know(fact("momsperiod", "månad"))
    ctx.shown = [ctx.a.row("moms", "2027-10")]


@given(parsers.parse("att ärende {number:d} bara finns i tenant B"))
def _(ctx: Ctx, number: int) -> None:
    ctx.b.cases(number)


@when(parsers.parse('kalendern visas den "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.a.today(day)
    ctx.shown = ctx.a.rows()


@when("kalendern visas")
def _(ctx: Ctx) -> None:
    try:
        ctx.shown = ctx.a.rows()
    except ToolFailed as failure:
        ctx.failure = failure


@when(parsers.parse('tenant B visar sin kalender den "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.b.today(day)
    ctx.shown = ctx.b.rows()


@when(parsers.parse('markeringen tas bort den "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.a.today(day)
    ctx.a.mark(ctx.a.row("moms", "2027-Q1"), done=False)
    ctx.shown = ctx.a.rows()


@when("raderna 1, 2 och 3 markeras som klara")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.a.mark(*ctx.shown[:3])


@when("rad 2 markeras som inte klar")
def _(ctx: Ctx) -> None:
    ctx.a.mark(ctx.shown[1], done=False)


@when("rad 2 i den visade listan markeras som klar")
def _(ctx: Ctx) -> None:
    ctx.a.mark(ctx.shown[1])


@when("rad 1 och en okänd kod markeras som klara")
def _(ctx: Ctx) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.a.mark(ctx.shown[0], {"kod": "ZZZZZZ"})
    ctx.failure = caught.value


@when("tenant A klarmarkerar rad 1 i den")
def _(ctx: Ctx) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.a.mark(ctx.shown[0])
    ctx.failure = caught.value


@when("tenant A och tenant B visar sina kalendrar")
def _(ctx: Ctx) -> None:
    ctx.shown, ctx.before = ctx.a.rows(), ctx.b.rows()


@when(parsers.parse('intervallet ändras till kvartal från "{start}" med nästa datum "{following}"'))
def _(ctx: Ctx, start: str, following: str) -> None:
    ctx.a.edit(CUSTOM, start, intervall="kvartal", nasta_datum=following)


@when(parsers.parse('den får den egna dagen "{day}" med anledningen "{reason}"'))
def _(ctx: Ctx, day: str, reason: str) -> None:
    assert ctx.a.own_day(day)["anledning"] == reason


@when("den egna dagen tas bort")
def _(ctx: Ctx) -> None:
    ctx.a.own_day(None)


@when(parsers.parse('företagsprofilen ändras så att bolaget inte är arbetsgivare från "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.a.know(fact("arbetsgivare", False, day))


@when(parsers.parse('aktiviteten "{name}" avslutas'))
def _(ctx: Ctx, name: str) -> None:
    ctx.before = ctx.a.rows()
    with pytest.raises(ToolFailed) as caught:
        ctx.a.end(name, "2027-06-01")
    ctx.failure = caught.value


@when("parametrarna granskas")
def _(ctx: Ctx) -> None:
    assert {tool.name for tool in ctx.tools} >= TOOLS


@when(parsers.parse("användaren kopplar ärende {number:d} till den"))
def _(ctx: Ctx, number: int) -> None:
    ctx.a.link(number, period="2027-10")


@when(parsers.parse("användaren kopplar ärende {number:d} till en aktivitet i tenant A"))
def _(ctx: Ctx, number: int) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.a.link(number)
    ctx.failure = caught.value


@then(parsers.parse('står momsen för "{period}" först med status "{status}"'))
def _(ctx: Ctx, period: str, status: str) -> None:
    first = ctx.shown[0]
    assert (key(first), first["status"]) == (("moms", period), status)
    assert first["nummer"] == 1


@then(parsers.parse('visar kalendern den med status "{status}" och vem som markerade den'))
def _(ctx: Ctx, status: str) -> None:
    row = ctx.a.row("moms", "2027-Q1")
    assert (row["status"], row["klar"]["vem"]) == (status, EMIL)


@then(parsers.parse('har momsen för "{period}" status "{status}"'))
def _(ctx: Ctx, period: str, status: str) -> None:
    [row] = [row for row in ctx.shown if key(row) == ("moms", period)]
    assert row["status"] == status
    assert "klar" not in row


@then("är de tre aktiviteterna klara och rad 4 och 5 oförändrade")
def _(ctx: Ctx) -> None:
    rows = five_again(ctx.a)
    assert [row["status"] for row in rows[:3]] == ["klar"] * 3
    assert rows[3:] == ctx.shown[3:]


@then("svaret räknar upp de tre med aktivitet och period")
def _(ctx: Ctx) -> None:
    assert [key(row) for row in ctx.answer["andrade"]] == [key(row) for row in ctx.shown[:3]]
    assert ctx.answer["oforandrade"] == []


@then("har rad 2 den status den hade före, och rad 1 och 3 är klara")
def _(ctx: Ctx) -> None:
    rows = five_again(ctx.a)
    assert rows[1] == ctx.shown[1]
    assert [rows[0]["status"], rows[2]["status"]] == ["klar", "klar"]


@then(parsers.parse('är momsen för "{period}" klar och den nya aktiviteten oförändrad'))
def _(ctx: Ctx, period: str) -> None:
    assert ctx.a.row("moms", period)["status"] == "klar"
    assert ctx.a.row(CUSTOM, "2027-05")["status"] == "kommande"


@then("säger svaret vilken kod som inte finns")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    [error] = ctx.failure.problem["errors"]
    assert error["code"] == "UNKNOWN_ROW"
    assert "ZZZZZZ" in error["message"]
    assert ctx.shown[0]["kod"] not in error["message"]


@then("rad 1 är oförändrad")
def _(ctx: Ctx) -> None:
    assert five_again(ctx.a) == ctx.shown


@then("säger svaret att koden inte finns")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert codes(ctx.failure) == ["UNKNOWN_ROW"]


@then("inget ändras hos tenant B")
def _(ctx: Ctx) -> None:
    assert ctx.b.rows() == ctx.shown


@then("finns aktiviteten bara hos tenant A")
def _(ctx: Ctx) -> None:
    assert CUSTOM in {row["aktivitet"] for row in ctx.shown}
    assert CUSTOM not in {row["aktivitet"] for row in ctx.before}


@then(parsers.parse('infaller den "{first}", "{second}", "{third}" och "{fourth}" fram till juli'))
def _(ctx: Ctx, first: str, second: str, third: str, fourth: str) -> None:
    assert ctx.a.days(CUSTOM, till="2027-07-31") == [first, second, third, fourth]


@then(
    parsers.parse('har den status "{status}", den egna dagen "{day}" och lagens dag "{ordinary}"')
)
def _(ctx: Ctx, status: str, day: str, ordinary: str) -> None:
    [row] = [row for row in ctx.shown if key(row) == ("moms", "2027-Q1")]
    assert (row["status"], row["sista_dag"], row["ordinarie_dag"]) == (status, day, ordinary)
    assert row["anledning"] == "beviljat anstånd"


@then("gäller lagens dag igen")
def _(ctx: Ctx) -> None:
    row = ctx.a.row("moms", "2027-Q1")
    assert row["sista_dag"] == "2027-05-12"
    assert not {"ordinarie_dag", "anledning"} & set(row)


@then(parsers.parse('är den sista arbetsgivardeklarationen den för "{period}"'))
def _(ctx: Ctx, period: str) -> None:
    rows = ctx.a.rows(fran=START, till="2028-06-30")
    periods = [row["period"] for row in rows if row["aktivitet"] == "arbetsgivardeklaration"]
    assert periods == [f"2027-{month:02}" for month in range(1, 7)]
    assert periods[-1] == period


@then("underkänns det och momsen finns kvar i kalendern")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert codes(ctx.failure) == ["STATUTORY_ACTIVITY"]
    assert ctx.a.rows() == ctx.before


@then("anger svaret att momsperioden saknas och hänvisar till onboardingen")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    [error] = ctx.failure.problem["errors"]
    assert error["code"] == "INCOMPLETE_PROFILE"
    assert "momsperiod" in error["message"]
    assert "visa_bolagsuppgifter" in ctx.failure.problem["detail"]


@then("har inget verktyg en parameter för tenant")
def _(ctx: Ctx) -> None:
    for tool in ctx.tools:
        for name in cast("dict[str, Any]", tool.input_schema.get("properties", {})):
            assert not {"tenant", "bolag", "foretag"} & set(name.lower().split("_")), tool.name


@then(
    parsers.parse(
        "visar kalendern ärende {number:d} med titel och status vid momsdeklarationen för oktober"
    )
)
def _(ctx: Ctx, number: int) -> None:
    linked = {"nummer": number, "titel": "Kvitto från hotellet", "status": "öppet"}
    row = ctx.a.row("moms", "2027-10")
    assert row["arenden"] == [linked]
    assert ctx.shown == [{name: value for name, value in row.items() if name != "arenden"}]


@then("säger svaret att ärendet inte finns")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert ctx.failure.problem["code"] == "NOT_FOUND"
    assert "ärende 12" in ctx.failure.problem["detail"]


@then("ingen koppling sparas")
def _(ctx: Ctx) -> None:
    ctx.a.cases(12)  # A link to number 12 would show now.
    assert "arenden" not in ctx.a.row("moms", "2027-Q1")


# --- What is shown ---


def test_without_dates_the_coming_90_days_and_everything_overdue_are_shown(a: Company) -> None:
    a.add(first="2027-01-31")
    a.today("2027-04-01")
    answer = a.show()
    assert (answer["idag"], answer["raknat_fran"]) == ("2027-04-01", START)
    assert [(row["nummer"], row["sista_dag"], row["status"]) for row in answer["rader"]] == [
        (1, "2027-01-31", "försenad"),
        (2, "2027-02-28", "försenad"),
        (3, "2027-03-31", "försenad"),
        (4, "2027-04-30", "kommande"),
        (5, "2027-05-12", "kommande"),
        (6, "2027-05-31", "kommande"),
        (7, "2027-06-30", "kommande"),  # the 90th day
    ]


def test_an_activity_is_not_overdue_on_its_last_day(a: Company) -> None:
    a.today("2027-05-12")
    assert a.row("moms", "2027-Q1")["status"] == "kommande"
    a.today("2027-05-13")
    assert a.row("moms", "2027-Q1")["status"] == "försenad"


def test_what_was_done_lately_is_shown_for_30_days(a: Company) -> None:
    a.add(first="2027-01-31")
    a.today("2027-04-01")
    a.mark(a.row(CUSTOM, "2027-01"))
    for day, visible in (("2027-05-01", True), ("2027-05-02", False)):
        a.today(day)
        assert ("2027-01" in {row["period"] for row in a.rows()}) == visible


def test_dates_show_exactly_those_days(a: Company) -> None:
    a.add(first="2027-01-31")
    rows = a.rows(fran="2027-02-28", till="2027-05-12")
    assert [row["sista_dag"] for row in rows] == [
        "2027-02-28",
        "2027-03-31",
        "2027-04-30",
        "2027-05-12",
    ]


def test_only_an_end_keeps_what_is_overdue(a: Company) -> None:
    a.add(first="2027-03-31")
    rows = a.rows(till="2027-12-31")
    assert (rows[0]["status"], rows[0]["sista_dag"]) == ("försenad", "2027-03-31")
    assert rows[-1]["sista_dag"] == "2027-12-31"


def test_a_row_says_which_rule_it_follows(a: Company) -> None:
    a.add()
    assert a.row("moms", "2027-Q1")["regel"] == "R-FRIST-03"
    assert a.row(CUSTOM, "2027-01")["regel"] is None


def test_periods_before_the_profile_are_left_out(a: Company) -> None:
    rows = a.rows(fran=START, till="2028-12-31")
    vat = [row["period"] for row in rows if row["aktivitet"] == "moms"]
    assert vat[0] == "2027-Q1"  # not 2026-Q4, which was due in February
    meetings = [row["period"] for row in rows if row["aktivitet"] == "årsstämma"]
    assert meetings == ["2027"]


def test_a_period_that_the_profile_begins_in_is_shown(server: Server) -> None:
    company = new_company(server)
    company.onboard("2027-02-15", momsperiod="år")
    company.today("2027-03-01")
    assert company.row("moms", "2027")["sista_dag"] == "2028-08-17"


@pytest.mark.parametrize(
    "dates",
    [{"fran": "2027-06-01", "till": "2027-05-01"}, {"till": "2031-01-01"}],
)
def test_impossible_dates_are_refused(a: Company, dates: dict[str, str]) -> None:
    with pytest.raises(ToolFailed) as caught:
        a.show(**dates)
    assert codes(caught.value) == ["INVALID_DATE"]


def test_a_company_without_a_profile_is_sent_to_the_onboarding(server: Server) -> None:
    with pytest.raises(ToolFailed) as caught:
        new_company(server).show()
    problem = caught.value.problem
    assert set(codes(caught.value)) == {"INCOMPLETE_PROFILE"}
    missing = " ".join(error["message"] for error in problem["errors"])
    assert all(name in missing for name in FACTS)
    assert "bransch" not in missing
    assert "visa_bolagsuppgifter" in problem["detail"]


# --- Financial years ---


def test_the_answer_says_which_years_are_not_in_fortnox(a: Company) -> None:
    dates = {"fran": START, "till": "2028-06-30"}
    first, second = "2027-01-01–2027-12-31", "2028-01-01–2028-12-31"
    assert a.show(**dates)["beraknade_rakenskapsar"] == [first, second]
    a.fetch_years(FinancialYear(date(2027, 1, 1), date(2027, 12, 31), CompanyForm.AB))
    assert a.show(**dates)["beraknade_rakenskapsar"] == [second]
    assert a.show(fran=START, till="2027-12-31")["beraknade_rakenskapsar"] == []


def test_a_year_that_has_ended_is_also_named(a: Company) -> None:
    answer = a.show(fran="2028-06-01", till="2028-06-30")
    assert [key(row) for row in answer["rader"]] == [("årsstämma", "2027")]
    assert answer["beraknade_rakenskapsar"] == ["2027-01-01–2027-12-31"]


def test_what_is_left_is_shown_after_a_company_has_ceased(a: Company) -> None:
    ceased = FinancialYear(
        date(2027, 1, 1), date(2027, 6, 30), CompanyForm.AB, YearDeviation.CEASED
    )
    a.fetch_years(ceased)
    a.today("2027-07-01")
    assert ("moms", "2027-Q2") in {key(row) for row in a.rows()}


def test_the_years_of_fortnox_decide(a: Company) -> None:
    started = FinancialYear(
        date(2026, 9, 14), date(2027, 12, 31), CompanyForm.AB, YearDeviation.STARTED
    )
    a.fetch_years(started)
    row = a.row("årsstämma", "2026-09/2027-12")
    assert row["sista_dag"] == "2028-06-30"


def test_another_year_end_than_in_fortnox_is_asked_about(a: Company) -> None:
    a.fetch_years(FinancialYear(date(2026, 7, 1), date(2027, 6, 30), CompanyForm.AB))
    with pytest.raises(ToolFailed) as caught:
        a.show()
    [error] = caught.value.problem["errors"]
    assert error["code"] == "INCOMPLETE_PROFILE"
    assert "rakenskapsarets_sista_manad" in error["message"]


def test_a_new_year_end_begins_after_the_year_that_runs(a: Company) -> None:
    a.know(fact("rakenskapsarets_sista_manad", 6, "2028-01-01"))
    rows = a.rows(fran=START, till="2030-01-31")
    meetings = [row["period"] for row in rows if row["aktivitet"] == "årsstämma"]
    assert meetings == ["2027", "2028-01/2028-06", "2028-07/2029-06"]


# --- Codes and marks ---


def test_a_code_always_gives_the_activity_of_its_row(a: Company) -> None:
    a.know(fact("arbetsgivare", True), fact("preliminarskatt", True))
    a.add()
    rows = a.rows(fran=START, till="2029-12-31")
    assert len(rows) > 100
    assert len({row["kod"] for row in rows}) == len(rows)
    assert all(len(row["kod"]) == 6 for row in rows)
    # What is chosen lies anywhere in the list and comes in any order.
    chosen = rows[::7][::-1]
    assert [key(row) for row in a.mark(*chosen)["andrade"]] == [key(row) for row in chosen]
    after = a.rows(fran=START, till="2029-12-31")
    done = {key(row) for row in after if row["status"] == "klar"}
    assert done == {key(row) for row in chosen}
    a.add("Betala hyran", START)
    codes = {key(row): row["kod"] for row in a.rows(fran=START, till="2029-12-31")}
    assert all(codes[key(row)] == row["kod"] for row in rows)


def test_a_mark_says_what_was_already_so(a: Company) -> None:
    rows = five_rows(a)
    a.mark(rows[0])
    answer = a.mark(rows[0], rows[1], rows[1])
    assert [key(row) for row in answer["andrade"]] == [key(rows[1])]
    assert [key(row) for row in answer["oforandrade"]] == [key(rows[0])]


def test_marking_again_keeps_who_did_it_first(a: Company, server: Server) -> None:
    server.role(a.tenant, AUDITOR, Role.MANAGER)
    row = a.row("moms", "2027-Q1")
    a.mark(row)
    colleague = Company(server, a.tenant, Claude(server, a.tenant, AUDITOR))
    colleague.mark(row)
    assert a.row("moms", "2027-Q1")["klar"]["vem"] == EMIL


def test_who_undid_a_mark_is_saved(a: Company, server: Server) -> None:
    row = a.row("moms", "2027-Q1")
    a.mark(row)
    a.mark(row, done=False)
    with tenant_session(server.db.app, a.tenant) as conn:
        history = calendar_tools.CompanyCalendar(conn, datetime.now(UTC)).history(row["kod"])
    assert [(mark.done, mark.by) for mark in history] == [(True, EMIL), (False, EMIL)]
    assert history[0].at <= history[1].at


def test_a_reader_can_look_but_not_mark(a: Company, server: Server) -> None:
    server.role(a.tenant, AUDITOR, Role.READER)
    reader = Company(server, a.tenant, Claude(server, a.tenant, AUDITOR))
    rows = reader.rows()
    with pytest.raises(ToolFailed) as caught:
        reader.mark(rows[0])
    assert caught.value.problem["code"] == "READ_ONLY"
    assert a.rows() == rows


# --- The company's own activities ---


def test_a_new_activity_answers_with_its_next_days(a: Company) -> None:
    answer = a.add(first="2027-01-31", sista_datum="2027-06-30")
    assert answer["aktivitet"] == CUSTOM
    assert answer["kommande"] == ["2027-05-31", "2027-06-30"]
    assert a.days(CUSTOM)[-1] == "2027-06-30"


@pytest.mark.parametrize("name", [CUSTOM, CUSTOM.upper(), "moms", "Moms "])
def test_a_name_points_out_one_activity(a: Company, name: str) -> None:
    a.add()
    with pytest.raises(ToolFailed) as caught:
        a.add(name)
    assert codes(caught.value) == ["NAME_TAKEN"]


def test_an_activity_cannot_begin_before_the_calendar(a: Company) -> None:
    with pytest.raises(ToolFailed) as caught:
        a.add(first="2026-12-31")
    assert codes(caught.value) == ["INVALID_DATE"]


def test_a_new_name_keeps_the_days_and_what_is_done(a: Company) -> None:
    a.add()
    a.mark(a.row(CUSTOM, "2027-01"))
    a.edit(CUSTOM, "2027-02-01", namn="Mejla revisorn")
    assert a.row(CUSTOM, "2027-01")["status"] == "klar"
    # Still the last day of each month, although February is short.
    assert a.days("Mejla revisorn", till="2027-04-30") == ["2027-02-28", "2027-03-31", "2027-04-30"]
    a.end("Mejla revisorn", "2027-03-01")
    assert a.days("Mejla revisorn") == ["2027-02-28"]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({}, "NOTHING_TO_CHANGE"),
        ({"intervall": "kvartal"}, "INVALID_DATE"),  # no next day
        ({"nasta_datum": "2027-04-14"}, "INVALID_DATE"),  # before the change
        ({"nasta_datum": "2027-04-30"}, "INVALID_DATE"),  # April already has a day
    ],
)
def test_a_change_that_is_not_clear_is_refused(
    a: Company, changes: dict[str, str], code: str
) -> None:
    a.add(first="2027-01-10")
    before = a.days(CUSTOM)
    with pytest.raises(ToolFailed) as caught:
        a.edit(CUSTOM, "2027-04-15", **changes)
    assert codes(caught.value) == [code]
    assert a.days(CUSTOM) == before


def test_an_ended_activity_keeps_its_past_and_can_begin_again(a: Company) -> None:
    a.add()
    a.mark(a.row(CUSTOM, "2027-01"))
    assert a.end(CUSTOM, "2027-03-01")["kommande"] == []
    assert a.days(CUSTOM) == ["2027-01-31", "2027-02-28"]
    with pytest.raises(ToolFailed) as caught:
        a.edit(CUSTOM, "2027-04-01", namn="Mejla revisorn")
    assert codes(caught.value) == ["INVALID_DATE"]
    assert a.days(CUSTOM) == ["2027-01-31", "2027-02-28"]
    a.edit(CUSTOM, "2027-09-01", intervall="kvartal", nasta_datum="2027-09-15")
    assert a.days(CUSTOM) == ["2027-01-31", "2027-02-28", "2027-09-15", "2027-12-15"]
    assert a.row(CUSTOM, "2027-01")["status"] == "klar"


def test_a_new_name_leaves_a_planned_change(a: Company) -> None:
    a.add()
    a.edit(CUSTOM, "2027-06-01", intervall="kvartal", nasta_datum="2027-06-30")
    before = a.days(CUSTOM)
    assert before[-2:] == ["2027-09-30", "2027-12-30"]
    a.edit(CUSTOM, "2027-01-01", namn="Mejla revisorn")
    assert a.days("Mejla revisorn") == before


def test_a_new_name_does_not_fill_a_pause(a: Company) -> None:
    a.add()
    a.end(CUSTOM, "2027-03-01")
    a.edit(CUSTOM, "2027-09-01", nasta_datum="2027-11-30")
    a.edit(CUSTOM, "2027-05-01", namn="Mejla revisorn")
    assert a.days(CUSTOM) == ["2027-01-31", "2027-02-28"]
    assert a.days("Mejla revisorn") == ["2027-11-30", "2027-12-30"]


def test_what_follows_the_law_cannot_be_changed(a: Company) -> None:
    with pytest.raises(ToolFailed) as caught:
        a.edit("moms", "2027-06-01", namn="Momsen")
    [error] = caught.value.problem["errors"]
    assert error["code"] == "STATUTORY_ACTIVITY"
    assert "egen dag" in error["message"]


def test_an_unknown_activity_or_period_does_not_exist(a: Company) -> None:
    a.add()
    attempts = (
        lambda: a.end("Finns inte", "2027-06-01"),
        lambda: a.own_day("2027-06-14", activity="Finns inte"),
        lambda: a.own_day("2027-06-14", period="2027-05"),
        lambda: a.own_day("2027-06-14", activity=CUSTOM, period="2027-Q1"),
    )
    for attempt in attempts:
        with pytest.raises(ToolFailed) as caught:
            attempt()
        assert caught.value.problem["code"] == "NOT_FOUND"


# --- Own days and cases ---


def test_an_own_day_decides_where_the_activity_is_shown(a: Company) -> None:
    row = a.own_day("2027-05-05")
    assert (row["status"], row["ordinarie_dag"]) == ("försenad", "2027-05-12")
    a.own_day("2027-12-01")
    assert key(row) not in {key(row) for row in a.rows()}
    assert key(row) in {key(row) for row in a.rows(fran="2027-12-01", till="2027-12-01")}
    assert a.own_day(None)["sista_dag"] == "2027-05-12"


def test_an_open_case_does_not_stop_a_mark_but_is_mentioned(a: Company) -> None:
    a.cases(2)
    a.link(1)
    a.link(2)
    a.claude.change("uppdatera_arende", nummer=2, andringar={"status": "klart"})
    [row] = a.mark(a.row("moms", "2027-Q1"))["andrade"]
    assert row["status"] == "klar"
    assert [case["nummer"] for case in row["arenden"] if case["status"] != "klart"] == [1]


def test_a_link_can_be_removed_and_leaves_the_case_as_it_is(a: Company) -> None:
    a.cases()
    before = a.claude.use("visa_arende", nummer=1)
    a.link(1)
    a.claude.change("koppla_arende", aktivitet="moms", period="2027-Q1", arende=1, ta_bort=True)
    assert "arenden" not in a.row("moms", "2027-Q1")
    assert a.claude.use("visa_arende", nummer=1) == before


def test_the_tools_say_how_the_rows_are_used(a: Company) -> None:
    tools = {tool.name: tool.description or "" for tool in a.claude.tools()}
    assert "nummer" in tools["visa_kalender"] and "tabell" in tools["visa_kalender"]
    assert "senast" in tools["klarmarkera"] and "ångra" in tools["klarmarkera"].lower()


def test_the_time_is_that_of_sweden(a: Company, server: Server) -> None:
    late = datetime(2027, 5, 12, 22, 30, tzinfo=UTC)
    server.app.dependency_overrides[calendar_tools.now] = lambda: late
    assert a.show()["idag"] == str(late.date() + timedelta(days=1))


# --- The reconciliation in the calendar ---


# The list of all companies is bound in test_all_companies.py.


@scenario(RECONCILIATION, "Avstämningen återkommer varje månad")
def test_reconciliation_recurs() -> None: ...


@scenario(RECONCILIATION, "Månaden ska vara avstämd sista dagen i nästa månad")
def test_reconciliation_due_day() -> None: ...


@scenario(RECONCILIATION, "Aktiviteten blir klar när allt är godkänt")
def test_reconciliation_done_when_approved() -> None: ...


@scenario(RECONCILIATION, "Aktiviteten öppnas igen när ett underlag ändras")
def test_reconciliation_opens_again() -> None: ...


@scenario(RECONCILIATION, "Ett bolag utan avstämningskonton har ingen avstämning")
def test_reconciliation_no_accounts() -> None: ...


@scenario(RECONCILIATION, "Kalendern säger inte emot ett godkännande")
def test_reconciliation_approval_is_not_contradicted() -> None: ...


@scenario(RECONCILIATION, "Avstämningen klarmarkeras trots att något saknas")
def test_reconciliation_marked_anyway() -> None: ...


@scenario(RECONCILIATION, "Momsen visar vilka månader som inte är avstämda")
def test_reconciliation_vat_shows_months() -> None: ...


@given(parsers.parse('ett bolag som stämmer av 1930 varje månad från "{start}"'))
def _(ctx: Ctx, start: str) -> None:
    ctx.a.reconciles("1930", start=start)


@given("ett bolag utan avstämningskonton")
def _(ctx: Ctx) -> None:
    assert ctx.a.claude.use("visa_avstamningskonton")["konton"] == []


@given("att två av tre avstämningar för januari är godkända")
def _(ctx: Ctx) -> None:
    ctx.a.today("2027-02-10")
    ctx.a.reconciles("1930", "1940", "1950")
    ctx.a.approve("1930")
    ctx.a.approve("1940")
    row = ctx.a.row("avstämning", "2027-01")
    assert (row["status"], row["avstamningar"]) == ("kommande", "2 av 3 klara")


@given('att "avstämning" för "2027-01" är klar')
def _(ctx: Ctx) -> None:
    ctx.a.today("2027-02-10")
    ctx.a.reconciles("1930")
    ctx.a.approve("1930")
    assert ctx.a.row("avstämning", "2027-01")["status"] == "klar"


@given("ett bolag med kvartalsmoms där bara januari är avstämd")
def _(ctx: Ctx) -> None:
    ctx.a.today("2027-04-10")
    ctx.a.reconciles("1930")
    ctx.a.approve("1930")


@when(parsers.parse('kalendern för "{start}" till "{end}" visas'))
def _(ctx: Ctx, start: str, end: str) -> None:
    ctx.shown = ctx.a.rows(fran=start, till=end)


@when(parsers.parse('aktiviteten "{activity}" för "{period}" beräknas'))
def _(ctx: Ctx, activity: str, period: str) -> None:
    ctx.shown = [ctx.a.row(activity, period)]


@when("Emil godkänner den tredje")
def _(ctx: Ctx) -> None:
    ctx.a.approve("1950")


@when("ett nytt kontoutdrag för januari läses in")
def _(ctx: Ctx) -> None:
    ctx.a.read_in("1930", "bank", at="100,00")


@when("klarmarkeringen av den ångras i kalendern")
def _(ctx: Ctx) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.a.mark(ctx.a.row("avstämning", "2027-01"), done=False)
    ctx.failure = caught.value


@when('"avstämning" för "2027-01" klarmarkeras i kalendern')
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.a.mark(ctx.a.row("avstämning", "2027-01"))


@then('finns en "avstämning" för "2027-01", "2027-02" och "2027-03"')
def _(ctx: Ctx) -> None:
    found = [row["period"] for row in ctx.shown if row["aktivitet"] == "avstämning"]
    assert found == ["2027-01", "2027-02", "2027-03"]


@then(parsers.parse('är sista dagen "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    [row] = ctx.shown
    assert (row["sista_dag"], row["regel"]) == (day, None)


@then('är "avstämning" för "2027-01" klar')
def _(ctx: Ctx) -> None:
    row = ctx.a.row("avstämning", "2027-01")
    assert (row["status"], row["avstamningar"]) == ("klar", "3 av 3 klara")
    assert row["klar"]["vem"] == EMIL
    assert "aterstar" not in row


@then('är "avstämning" för "2027-01" inte klar')
def _(ctx: Ctx) -> None:
    row = ctx.a.row("avstämning", "2027-01")
    assert (row["status"], row["avstamningar"]) == ("kommande", "0 av 1 klara")
    assert row["aterstar"] == [
        {"namn": "Bank 1930", "konton": ["1930"], "status": "ändrad efter godkännandet"}
    ]
    assert "klar" not in row


@then('saknas "avstämning"')
def _(ctx: Ctx) -> None:
    assert ctx.shown
    assert "avstämning" not in {row["aktivitet"] for row in ctx.shown}


@then(parsers.parse('nekas det med felet "{code}" och den är fortfarande klar'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None
    [error] = ctx.failure.problem["errors"]
    assert error["code"] == code
    assert "godkann_avstamning" in error["message"]
    assert ctx.a.row("avstämning", "2027-01")["status"] == "klar"


@then(parsers.parse('är den klar och svaret säger "{count}" och vilket konto som återstår'))
def _(ctx: Ctx, count: str) -> None:
    [row] = ctx.answer["andrade"]
    assert (row["status"], row["avstamningar"]) == ("klar", count)
    assert [each["konton"] for each in row["aterstar"]] == [["1950"]]


@then(parsers.parse('visar momsen för "{period}" att "{first}" och "{second}" inte är avstämda'))
def _(ctx: Ctx, period: str, first: str, second: str) -> None:
    [vat] = [row for row in ctx.shown if key(row) == ("moms", period)]
    assert vat["ej_avstamda"] == [first, second]


def test_an_approval_that_is_taken_back_opens_the_month(a: Company) -> None:
    a.reconciles("1930")
    a.approve("1930")
    a.approve("1930", approved=False)
    row = a.row("avstämning", "2027-01")
    assert (row["status"], row["avstamningar"]) == ("försenad", "0 av 1 klara")
    assert row["aterstar"][0]["status"] == "stämmer"


def test_a_mark_of_a_person_stays_until_it_is_taken_away(a: Company) -> None:
    a.reconciles("1930")
    a.mark(a.row("avstämning", "2027-01"))
    a.read_in("1930", "bank", at="100,00")
    row = a.row("avstämning", "2027-01")
    assert (row["status"], row["avstamningar"]) == ("klar", "0 av 1 klara")
    assert "2027-01" in a.row("moms", "2027-Q1")["ej_avstamda"]
    [row] = a.mark(row, done=False)["andrade"]
    assert row["status"] == "försenad"


def test_a_quarterly_account_belongs_to_the_last_month_of_the_quarter(a: Company) -> None:
    a.reconciles("1930")
    a.reconciles("1940", interval="kvartal")
    counts = {
        row["period"]: row["avstamningar"]
        for row in a.rows(fran=START, till="2027-08-31")
        if row["aktivitet"] == "avstämning"
    }
    assert counts == {
        f"2027-0{month}": f"0 av {2 if month in (3, 6) else 1} klara" for month in range(1, 8)
    }


def test_the_other_activities_are_the_same_with_a_reconciliation(a: Company) -> None:
    a.know(fact("arbetsgivare", True))
    a.add()
    before = a.rows(fran=START, till="2028-12-31")
    a.reconciles("1930", start="2027-06-01")
    a.today("2027-05-10")
    after = [
        row for row in a.rows(fran=START, till="2028-12-31") if row["aktivitet"] != "avstämning"
    ]
    assert [row | {"nummer": 0} for row in after] == [row | {"nummer": 0} for row in before]


def test_the_reconciliation_ends_with_its_accounts(a: Company) -> None:
    a.reconciles("1930")
    for attempt in (
        lambda: a.end("avstämning", "2027-06-01"),
        lambda: a.edit("avstämning", "2027-06-01", namn="Bank"),
    ):
        with pytest.raises(ToolFailed) as caught:
            attempt()
        [error] = caught.value.problem["errors"]
        assert error["code"] == "STATUTORY_ACTIVITY"
        assert "satt_avstamningskonto" in error["message"]
    a.claude.change(
        "satt_avstamningskonto",
        typ="bank",
        namn="Bank 1930",
        konton=["1930"],
        intervall="månad",
        fran=START,
        till="2027-02-28",
    )
    assert a.days("avstämning") == ["2027-02-28", "2027-03-31"]


def test_a_reconciliation_has_own_days_and_cases(a: Company) -> None:
    a.reconciles("1930")
    a.cases()
    a.link(1, "avstämning", "2027-04")
    row = a.own_day("2027-05-08", "avstämning", "2027-04")
    assert (row["status"], row["ordinarie_dag"]) == ("försenad", "2027-05-31")
    assert [case["nummer"] for case in row["arenden"]] == [1]


def test_vat_only_mentions_months_that_have_ended(a: Company) -> None:
    a.reconciles("1930")  # It is the 10th of May.
    assert a.row("moms", "2027-Q2")["ej_avstamda"] == ["2027-04"]
    assert "ej_avstamda" not in a.row("moms", "2027-Q3")


def test_the_subledgers_need_the_accounting_method_only_when_they_begin(server: Server) -> None:
    company = new_company(server)
    company.today("2027-05-10")
    late = fact("bokforingsmetod", "kontantmetoden", "2027-03-01")
    known = {name: value for name, value in FACTS.items() if name != "bokforingsmetod"}
    company.know(*(fact(name, value) for name, value in known.items()), late)
    company.reconciles("1930")
    company.claude.change(
        "satt_avstamningskonto",
        typ="kundreskontra",
        namn="Kunder",
        konton=["1510"],
        intervall="månad",
        fran="2027-03-01",
    )
    # With the cash method only at the end of the year.
    assert company.row("avstämning", "2027-01")["avstamningar"] == "0 av 1 klara"
    assert company.row("avstämning", "2027-12")["avstamningar"] == "0 av 2 klara"
    company.approve("1930")
    assert company.row("avstämning", "2027-01")["status"] == "klar"


def test_a_subledger_without_a_method_is_refused_and_the_calendar_is_left(server: Server) -> None:
    company = new_company(server)
    company.today("2027-05-10")
    late = fact("bokforingsmetod", "faktureringsmetoden", "2027-03-01")
    known = {name: value for name, value in FACTS.items() if name != "bokforingsmetod"}
    company.know(*(fact(name, value) for name, value in known.items()), late)
    with pytest.raises(ToolFailed) as caught:
        company.claude.change(
            "satt_avstamningskonto",
            typ="kundreskontra",
            namn="Kunder",
            konton=["1510"],
            intervall="månad",
            fran=START,
        )
    assert codes(caught.value) == ["INCOMPLETE_PROFILE"]
    assert "bokforingsmetod" in str(caught.value)
    assert company.rows()


def test_nothing_is_reconciled_before_the_first_financial_year(a: Company) -> None:
    a.reconciles("1930")
    a.reconciles("1940", interval="år")
    first = FinancialYear(
        date(2027, 3, 1), date(2027, 12, 31), CompanyForm.AB, YearDeviation.STARTED
    )
    a.fetch_years(first)
    assert a.days("avstämning", "2027-05-31") == ["2027-04-30", "2027-05-31"]
    assert a.claude.use("visa_avstamning", period="2027-01")["rader"] == []
    assert a.claude.use("visa_avstamning")["period"] == "2027-03"
    a.today("2028-01-10")
    december = a.claude.use("visa_avstamning", period="2027-12")["rader"]
    assert [(row["konton"], row["fran"]) for row in december] == [
        (["1930"], "2027-12-01"),
        (["1940"], "2027-03-01"),
    ]
    assert a.row("avstämning", "2027-12")["avstamningar"] == "0 av 2 klara"


def test_the_first_and_last_reconciliations_follow_the_days_of_the_company(a: Company) -> None:
    a.reconciles("1930")
    a.reconciles("1940", interval="kvartal")
    only = FinancialYear(
        date(2027, 2, 15), date(2027, 12, 31), CompanyForm.AB, YearDeviation.STARTED
    )
    a.fetch_years(only)
    a.today("2027-12-10")
    shown = {
        month: [
            (row["konton"][0], row["fran"], row["per"])
            for row in a.claude.use("visa_avstamning", period=month)["rader"]
        ]
        for month in ("2027-01", "2027-02", "2027-03")
    }
    assert shown == {
        "2027-01": [],
        "2027-02": [("1930", "2027-02-15", "2027-02-28")],
        "2027-03": [("1930", "2027-03-01", "2027-03-31"), ("1940", "2027-02-15", "2027-03-31")],
    }


def test_a_company_that_ceases_within_a_quarter_has_a_last_reconciliation(a: Company) -> None:
    a.reconciles("1940", interval="kvartal")
    a.fetch_years(
        FinancialYear(date(2027, 1, 1), date(2027, 2, 28), CompanyForm.AB, YearDeviation.CEASED)
    )
    assert a.days("avstämning") == ["2027-03-31"]
    [last] = a.claude.use("visa_avstamning")["rader"]
    assert (last["fran"], last["per"]) == (START, "2027-02-28")
    a.read_in("1940", "bank")
    a.read_in("1940", "bokföring")
    a.approve("1940", "2027-02")
    assert a.row("avstämning", "2027-02")["status"] == "klar"


def test_an_activity_added_by_mistake_does_not_stop_the_others(a: Company) -> None:
    a.add("Misstaget")
    a.end("Misstaget", START)
    a.add("En annan")
    assert a.edit("En annan", "2027-06-01", namn="Den andra")["aktivitet"] == "Den andra"
    with pytest.raises(ToolFailed) as caught:
        a.end("moms", "2027-06-01")
    assert codes(caught.value) == ["STATUTORY_ACTIVITY"]


def test_nothing_is_reconciled_after_the_company_has_ceased(a: Company) -> None:
    a.reconciles("1930")
    a.reconciles("1940", interval="år")
    last = FinancialYear(date(2027, 1, 1), date(2027, 3, 31), CompanyForm.AB, YearDeviation.CEASED)
    a.fetch_years(last)
    assert a.days("avstämning") == ["2027-02-28", "2027-03-31", "2027-04-30"]
    assert a.row("avstämning", "2027-03")["avstamningar"] == "0 av 2 klara"
    assert a.claude.use("visa_avstamning", period="2027-04")["rader"] == []


def test_an_activity_that_already_had_the_name_can_be_renamed(a: Company) -> None:
    a.add()
    with a.server.db.owner.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE calendar_activities SET name = 'Avstämning' WHERE tenant_id = %s", (a.tenant,)
        )
    a.reconciles("1930")
    assert a.own_day("2027-05-08", "avstämning", "2027-04")["avstamningar"] == "0 av 1 klara"
    assert (
        a.edit("avstämning", "2027-06-01", namn="Vår avstämning")["aktivitet"] == "Vår avstämning"
    )
    assert a.days("Vår avstämning")
    with pytest.raises(ToolFailed) as caught:
        a.end("avstämning", "2027-06-01")
    assert codes(caught.value) == ["STATUTORY_ACTIVITY"]


def test_the_tools_say_how_the_reconciliation_is_shown(a: Company) -> None:
    tools = {tool.name: tool.description or "" for tool in a.claude.tools()}
    assert "avstamningar" in tools["visa_kalender"] and "ej_avstamda" in tools["visa_kalender"]
    assert "aterstar" in tools["klarmarkera"]
