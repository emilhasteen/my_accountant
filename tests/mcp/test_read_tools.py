"""Acceptance and property tests for the reading tools, bound to specs/mcp/lasverktyg.feature.

Everything goes through the MCP server, as when Claude uses it. The copy is filled
the way the fetch does it and the queue the way an approval does it.

The spec names the tools, the parameters and most fields. The shape around them,
where the spec is silent, is fixed here:

- ``visa_saldo(konton=[...])`` answers ``rakenskapsar``, ``hamtat`` and ``poster``, one
  per entry of ``konton`` in the same order, each with ``konton`` (the entry as sent),
  ``debet``, ``kredit``, ``saldo`` or ``forandring``, ``antal_verifikationer`` and
  ``pa_vag_till_fortnox`` (``debet``, ``kredit``, ``belopp``, ``antal_verifikationer``).
- ``sok_verifikationer`` answers ``rakenskapsar`` (or ``alla``), ``hamtat``, ``antal``,
  ``traffar`` (``nummer``, ``rakenskapsar``, ``bokforingsdag``, ``beskrivning``) and
  ``pa_vag_till_fortnox``, a list with ``rakenskapsar``, ``bokforingsdag`` and
  ``beskrivning``.
- ``visa_verifikation`` answers ``nummer``, ``rakenskapsar``, ``hamtat``,
  ``bokforingsdag``, ``beskrivning``, ``underlag`` and ``rader`` (``konto``,
  ``debet``, ``kredit``, ``text``).
- ``rakenskapsar`` is an integer. Where two years end in the same calendar year it is
  the last day as text, so that an answer can always be used in the next question.
- ``till_och_med`` also limits what is on its way to Fortnox.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, cast
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from conftest import AUDITOR, EMIL, Claude, Database, Login, Server, ToolFailed, running
from hypothesis import given as for_all
from hypothesis import settings
from hypothesis import strategies as st
from mcp.types import Tool
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.api.access import Role
from my_accountant.db.copy import FetchedVoucher, LedgerCopy, Snapshot
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.outbox import Outbox, OutboxEntry
from my_accountant.db.session import tenant_session
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.ledger.voucher import Voucher, VoucherRow

scenarios("mcp/lasverktyg.feature")

TOOLS = {"visa_saldo", "sok_verifikationer", "visa_verifikation"}
ZERO = Money(0)
SWEDEN = ZoneInfo("Europe/Stockholm")
# 14:00 in Swedish summer time.
FETCHED = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
THIS_YEAR = datetime.now(SWEDEN).year


def calendar_year(year: int, form: CompanyForm = CompanyForm.AB) -> FinancialYear:
    return FinancialYear(date(year, 1, 1), date(year, 12, 31), form)


NOW = calendar_year(THIS_YEAR)
LAST = calendar_year(THIS_YEAR - 1)
NEXT = calendar_year(THIS_YEAR + 1)


def debit(account: int, ore: int, text: str | None = None) -> VoucherRow:
    return VoucherRow(AccountNumber(account), Money(ore), ZERO, text)


def credit(account: int, ore: int, text: str | None = None) -> VoucherRow:
    return VoucherRow(AccountNumber(account), ZERO, Money(ore), text)


def pair(account: int, ore: int, counter: int = 1930) -> tuple[VoucherRow, ...]:
    return (debit(account, ore), credit(counter, ore))


def fetched(
    number: str,
    rows: tuple[VoucherRow, ...] = pair(5010, 10000),
    description: str = "Lokalhyra",
    year: FinancialYear = NOW,
    day: date | None = None,
) -> FetchedVoucher:
    return FetchedVoucher(
        financial_year=year,
        number=VoucherNumber.parse(number),
        booking_date=day or year.start + timedelta(days=40),
        description=description,
        rows=rows,
    )


def approved(
    rows: tuple[VoucherRow, ...] = pair(5010, 4000),
    description: str = "Städning",
    day: date = NOW.start + timedelta(days=50),
) -> Voucher:
    return Voucher(
        event_date=day,
        booking_date=day,
        description=description,
        counterparty="Städbolaget AB",
        source_document_ids=("U-1",),
        rows=rows,
    )


@dataclass
class Ctx:
    server: Server
    tenant: UUID
    claude: Claude
    other: UUID | None = None
    answer: dict[str, Any] = field(default_factory=lambda: {})
    failure: ToolFailed | None = None
    tools: list[Tool] = field(default_factory=lambda: [])

    def save(
        self,
        *vouchers: FetchedVoucher,
        years: tuple[FinancialYear, ...] = (LAST, NOW),
        complete: bool = False,
        tenant: UUID | None = None,
        fetched_at: datetime = FETCHED,
    ) -> None:
        snapshot = Snapshot(years, None, vouchers, fetched_at, complete)
        with tenant_session(self.server.db.sync, tenant or self.tenant) as conn:
            LedgerCopy(conn).save(snapshot)

    def queue(self, voucher: Voucher) -> OutboxEntry:
        with tenant_session(self.server.db.app, self.tenant) as conn:
            return Outbox(conn).queue(voucher, approved_by="Emil")

    def confirm(self, entry: OutboxEntry, number: str) -> None:
        with tenant_session(self.server.db.app, self.tenant) as conn:
            Outbox(conn).confirm(entry.id, VoucherNumber.parse(number))

    def balance(self, *accounts: str, **arguments: object) -> dict[str, Any]:
        return self.claude.use("visa_saldo", konton=list(accounts), **arguments)

    def post(self, account: str, **arguments: object) -> dict[str, Any]:
        [post] = self.balance(account, **arguments)["poster"]
        return post

    def search(self, **arguments: object) -> dict[str, Any]:
        return self.claude.use("sok_verifikationer", **arguments)

    def found(self, **arguments: object) -> list[str]:
        return [hit["nummer"] for hit in self.search(**arguments)["traffar"]]

    def show(self, number: str, **arguments: object) -> dict[str, Any]:
        return self.claude.use("visa_verifikation", nummer=number, **arguments)

    def refused(self, tool: str, **arguments: object) -> dict[str, Any]:
        """The problem that Claude gets to read."""
        with pytest.raises(ToolFailed) as caught:
            self.claude.use(tool, **arguments)
        return caught.value.problem

    def attempt(self, tool: str, **arguments: object) -> None:
        try:
            self.answer = self.claude.use(tool, **arguments)
        except ToolFailed as failure:
            self.failure = failure


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        yield server


def new_company(server: Server) -> Ctx:
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    return Ctx(server, tenant, Claude(server, tenant))


@pytest.fixture
def ctx(server: Server) -> Ctx:
    return new_company(server)


# --- Scenarios ---


@given(parsers.parse("att verifikationerna i år har 12 500,00 i debet på konto {account:d}"))
def _(ctx: Ctx, account: int) -> None:
    ctx.save(
        fetched("A1", pair(account, 1000000, 2440)),
        fetched("A2", pair(account, 250000, 2440)),
    )


@given(
    "att verifikationerna i år har 1 000,00 i debet på konto 5010 och 250,50 på konto 5410",
)
def _(ctx: Ctx) -> None:
    ctx.save(fetched("A1", pair(5010, 100000)), fetched("A2", pair(5410, 25050)))


@given("en hämtad bokföring")
def _(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))


@given("en verifikation med 100,00 på konto 5010 den 31 januari och en den 1 februari")
def _(ctx: Ctx) -> None:
    ctx.save(
        fetched("A1", day=date(THIS_YEAR, 1, 31)),
        fetched("A2", day=date(THIS_YEAR, 2, 1)),
    )


@given("att konto 5010 har saldot 100,00 och en godkänd verifikation på 40,00 väntar i kön")
def _(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    ctx.queue(approved())


@given("ett bolag vars bokföring aldrig har hämtats")
def _(ctx: Ctx) -> None:
    pass


@given('verifikationerna A1 "Hotell Malmö" på 1 200,00 och A2 "Hotell Lund" på 900,00')
def _(ctx: Ctx) -> None:
    ctx.save(
        fetched("A1", pair(5800, 120000), "Hotell Malmö"),
        fetched("A2", pair(5800, 90000), "Hotell Lund"),
    )


@given(
    "en verifikation med 1 000,00 på konto 5010, 250,00 på konto 2641 och 1 250,00 på konto 1930",
)
def _(ctx: Ctx) -> None:
    rows = (debit(5010, 100000), debit(2641, 25000), credit(1930, 125000))
    ctx.save(fetched("A1", rows))


@given('25 verifikationer med texten "Kaffe"')
def _(ctx: Ctx) -> None:
    ctx.save(
        *(
            fetched(f"A{n}", description="Kaffe", day=NOW.start + timedelta(days=n))
            for n in range(1, 26)
        )
    )


@given("verifikationen A12 i kopian")
def _(ctx: Ctx) -> None:
    rows = (debit(5010, 100000, "Hyra"), debit(2641, 25000), credit(1930, 125000))
    ctx.save(fetched("A12", rows, "Hyra januari", day=date(THIS_YEAR, 1, 25)))


@given("att A12 har hämtats och sedan försvunnit ur Fortnox")
def _(ctx: Ctx) -> None:
    ctx.save(fetched("A11"), fetched("A12"), complete=True)
    ctx.save(fetched("A11"), complete=True)


@given("verifikationen A1 i räkenskapsåren 2025 och 2026")
def _(ctx: Ctx) -> None:
    y2025, y2026 = calendar_year(2025), calendar_year(2026)
    ctx.save(
        fetched("A1", description="Från 2025", year=y2025),
        fetched("A1", description="Från 2026", year=y2026),
        years=(y2025, y2026),
    )


@given("räkenskapsår som slutar 2026-04-30 och 2026-12-31")
def _(ctx: Ctx) -> None:
    split_year = FinancialYear(date(2025, 5, 1), date(2026, 4, 30), CompanyForm.AB)
    short_year = FinancialYear(
        date(2026, 5, 1), date(2026, 12, 31), CompanyForm.AB, YearDeviation.CHANGED
    )
    ctx.save(
        fetched("A1", pair(5010, 11100), year=split_year),
        fetched("A1", pair(5010, 22200), year=short_year),
        years=(split_year, short_year),
    )


@given("att A12 finns i bolag B men inte i bolag A")
def _(ctx: Ctx) -> None:
    ctx.other = ctx.server.db.new_tenant()
    ctx.server.role(ctx.other, EMIL, Role.MANAGER)
    ctx.save(fetched("A12"), tenant=ctx.other)
    ctx.save(fetched("A1"))


@given("en revisor med rollen läsare")
def _(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    ctx.server.role(ctx.tenant, AUDITOR, Role.READER)
    ctx.claude = Claude(ctx.server, ctx.tenant, AUDITOR)


@given("listan över MCP-verktyg")
def _(ctx: Ctx) -> None:
    ctx.tools = ctx.claude.tools()


@when(parsers.parse('verktyget för saldo anropas med "{accounts}"'))
def _(ctx: Ctx, accounts: str) -> None:
    ctx.attempt("visa_saldo", konton=[accounts])


@when(parsers.parse('verktyget för saldo anropas med "{account}" till och med den 31 januari'))
def _(ctx: Ctx, account: str) -> None:
    ctx.attempt("visa_saldo", konton=[account], till_och_med=f"{THIS_YEAR}-01-31")


@when(parsers.parse('verktyget för saldo anropas med "{account}" för {year:d}'))
def _(ctx: Ctx, account: str, year: int) -> None:
    ctx.attempt("visa_saldo", konton=[account], rakenskapsar=year)


@when(parsers.parse('verktyget för sökning anropas med texten "{words}" och beloppet "{amount}"'))
def _(ctx: Ctx, words: str, amount: str) -> None:
    ctx.attempt("sok_verifikationer", text=words, belopp=amount)


@when(parsers.parse('verktyget för sökning anropas med konto {account} och beloppet "{amount}"'))
def _(ctx: Ctx, account: str, amount: str) -> None:
    ctx.attempt("sok_verifikationer", konto=account, belopp=amount)


@when(parsers.parse('verktyget för sökning anropas med texten "{words}"'))
def _(ctx: Ctx, words: str) -> None:
    ctx.attempt("sok_verifikationer", text=words)


@when(parsers.parse('verktyget för att visa en verifikation anropas med "{number}"'))
def _(ctx: Ctx, number: str) -> None:
    ctx.attempt("visa_verifikation", nummer=number)


@when(parsers.parse('verktyget för att visa en verifikation anropas med "{number}" för {year:d}'))
def _(ctx: Ctx, number: str, year: int) -> None:
    ctx.attempt("visa_verifikation", nummer=number, rakenskapsar=year)


@when(parsers.parse('verktyget för att visa en verifikation anropas med "{number}" i bolag A'))
def _(ctx: Ctx, number: str) -> None:
    ctx.attempt("visa_verifikation", nummer=number)


@when("parametrarna granskas")
def _(ctx: Ctx) -> None:
    assert {tool.name for tool in ctx.tools} >= TOOLS


def only_post(ctx: Ctx) -> dict[str, Any]:
    """The one post of the balance that was asked for."""
    assert ctx.failure is None, ctx.failure
    [post] = ctx.answer["poster"]
    return post


@then(parsers.parse('är kontots saldo "{amount}"'))
def _(ctx: Ctx, amount: str) -> None:
    assert only_post(ctx)["saldo"] == amount


@then(parsers.parse('är intervallets saldo "{amount}"'))
def _(ctx: Ctx, amount: str) -> None:
    post = only_post(ctx)
    assert (post["konton"], post["saldo"], post["antal_verifikationer"]) == (
        "5000-5999",
        amount,
        2,
    )
    assert (post["debet"], post["kredit"]) == (amount, "0,00")


@then("visar svaret räkenskapsåret och när kopian hämtades")
def _(ctx: Ctx) -> None:
    assert ctx.failure is None, ctx.failure
    assert ctx.answer["rakenskapsar"] == THIS_YEAR
    at = datetime.fromisoformat(ctx.answer["hamtat"])
    assert (at, at.utcoffset()) == (FETCHED, timedelta(hours=2))
    assert ctx.answer["bolag"] == "Testbolaget"


@then(parsers.parse('är kontots förändring "{amount}"'))
def _(ctx: Ctx, amount: str) -> None:
    assert only_post(ctx)["forandring"] == amount


@then("säger svaret att ingående balans saknas")
def _(ctx: Ctx) -> None:
    assert only_post(ctx)["ingaende_balans"] == "saknas"


@then("har kontot inget saldo")
def _(ctx: Ctx) -> None:
    assert "saldo" not in only_post(ctx)


@then(parsers.parse('blir felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None, ctx.answer
    assert ctx.failure.problem.get("code") == code


@then("visas 40,00 som på väg till Fortnox")
def _(ctx: Ctx) -> None:
    assert only_post(ctx)["pa_vag_till_fortnox"] == {
        "debet": "40,00",
        "kredit": "0,00",
        "belopp": "40,00",
        "antal_verifikationer": 1,
    }


@then("är den enda träffen A1")
def _(ctx: Ctx) -> None:
    assert ctx.failure is None, ctx.failure
    assert [hit["nummer"] for hit in ctx.answer["traffar"]] == ["A1"]
    assert ctx.answer["antal"] == 1


@then("finns ingen träff")
def _(ctx: Ctx) -> None:
    assert ctx.failure is None, ctx.failure
    assert (ctx.answer["traffar"], ctx.answer["antal"]) == ([], 0)
    # The same question about the row that has the amount does find it.
    assert ctx.found(konto="2641", belopp="250,00") == ["A1"]


@then("visas 20 träffar med den senaste bokföringsdagen först")
def _(ctx: Ctx) -> None:
    assert ctx.failure is None, ctx.failure
    hits = ctx.answer["traffar"]
    assert [hit["nummer"] for hit in hits] == [f"A{n}" for n in range(25, 5, -1)]
    days = [hit["bokforingsdag"] for hit in hits]
    assert days == sorted(days, reverse=True)


@then("är antalet 25")
def _(ctx: Ctx) -> None:
    assert ctx.answer["antal"] == 25


@then("visas bokföringsdag, beskrivning och alla rader")
def _(ctx: Ctx) -> None:
    assert ctx.failure is None, ctx.failure
    shown = ctx.answer
    assert (shown["nummer"], shown["rakenskapsar"]) == ("A12", THIS_YEAR)
    assert (shown["bokforingsdag"], shown["beskrivning"]) == (
        f"{THIS_YEAR}-01-25",
        "Hyra januari",
    )
    assert shown["rader"] == [
        {"konto": "5010", "debet": "1 000,00", "kredit": "0,00", "text": "Hyra"},
        {"konto": "2641", "debet": "250,00", "kredit": "0,00", "text": None},
        {"konto": "1930", "debet": "0,00", "kredit": "1 250,00", "text": None},
    ]
    assert datetime.fromisoformat(shown["hamtat"]) == FETCHED


@then("hänvisar svaret till Fortnox för underlaget")
def _(ctx: Ctx) -> None:
    assert ctx.answer["underlag"] == "kontrollera i Fortnox"


@then("visas verifikationen från 2025")
def _(ctx: Ctx) -> None:
    assert ctx.failure is None, ctx.failure
    assert (ctx.answer["beskrivning"], ctx.answer["rakenskapsar"]) == ("Från 2025", 2025)


@then(parsers.parse('blir felet "{code}" med båda slutdagarna'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None, ctx.answer
    assert ctx.failure.problem.get("code") == code
    said = json.dumps(ctx.failure.problem)
    assert "2026-04-30" in said
    assert "2026-12-31" in said


@then(parsers.parse('fungerar samma fråga för "{end}"'))
def _(ctx: Ctx, end: str) -> None:
    assert ctx.post("5010", rakenskapsar=end)["saldo"] == "111,00"
    assert ctx.post("5010", rakenskapsar="2026-12-31")["saldo"] == "222,00"
    # What an answer says about the year can be used in the next question.
    named = {hit["rakenskapsar"] for hit in ctx.search(konto="5010")["traffar"]}
    assert named == {end, "2026-12-31"}
    assert ctx.show("A1", rakenskapsar=end)["rakenskapsar"] == end


@then("finns verifikationen inte")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None, ctx.answer
    assert ctx.failure.problem.get("code") == "NOT_FOUND"
    assert ctx.found(konto="5010") == ["A1"]
    assert ctx.post("5010")["saldo"] == "100,00"
    assert ctx.other is not None
    assert Claude(ctx.server, ctx.other).use("visa_verifikation", nummer="A12")["nummer"] == "A12"


@then("får revisorn ett svar")
def _(ctx: Ctx) -> None:
    assert only_post(ctx)["saldo"] == "100,00"
    assert ctx.found(text="lokalhyra") == ["A1"]
    assert ctx.show("A1")["nummer"] == "A1"


@then("har inget verktyg en parameter för tenant")
def _(ctx: Ctx) -> None:
    names = [name for tool in ctx.tools for name in parameters(tool.input_schema)]
    assert not [name for name in names if "tenant" in name or "bolag" in name]


def parameters(schema: Any) -> Iterator[str]:
    """The name of every parameter, at any depth."""
    if isinstance(schema, dict):
        for key, value in cast("dict[str, Any]", schema).items():
            if key == "properties":
                yield from value
            yield from parameters(value)
    elif isinstance(schema, list):
        for value in cast("list[Any]", schema):
            yield from parameters(value)


# --- Rules from the spec without a scenario ---


def test_the_tools_are_reading_and_say_what_claude_needs_to_know(ctx: Ctx) -> None:
    tools = {tool.name: tool for tool in ctx.claude.tools()}
    assert tools.keys() >= TOOLS
    for name in TOOLS:
        annotations = tools[name].annotations
        assert annotations is not None
        assert annotations.read_only_hint is True
    said = {name: (tools[name].description or "").lower() for name in TOOLS}
    # Never add up yourself: ask for an interval. An empty account may be a wrong number.
    assert "intervall" in said["visa_saldo"]
    assert "fel" in said["visa_saldo"]
    together = " ".join(said.values())
    assert "underlag" in together
    assert "sok_arenden" in together


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("visa_saldo", {"konton": ["5010"]}),
        ("sok_verifikationer", {"text": "hyra"}),
        ("visa_verifikation", {"nummer": "A1"}),
    ],
)
def test_nothing_fetched_is_never_answered_with_nothing(
    ctx: Ctx, tool: str, arguments: dict[str, object]
) -> None:
    assert ctx.refused(tool, **arguments).get("code") == "NOT_FETCHED"


def test_every_answer_says_when_the_copy_was_fetched(ctx: Ctx) -> None:
    winter = datetime(2026, 1, 15, 23, 30, tzinfo=UTC)
    ctx.save(fetched("A1"), fetched_at=winter)
    for answer in (ctx.balance("5010"), ctx.search(text="lokalhyra"), ctx.show("A1")):
        at = datetime.fromisoformat(answer["hamtat"])
        assert (at, at.utcoffset()) == (winter, timedelta(hours=1))
        assert answer["bolag"] == "Testbolaget"


def test_several_accounts_and_intervals_are_answered_one_by_one(ctx: Ctx) -> None:
    ctx.save(
        fetched("A1", (debit(5010, 100), debit(5410, 200), credit(1930, 300))),
        fetched("A2", (debit(1930, 50), credit(5010, 50))),
    )
    answer = ctx.balance("1930", "5000-5999", "5010", "6000")
    bank, costs, rent, empty = answer["poster"]
    assert [post["konton"] for post in answer["poster"]] == ["1930", "5000-5999", "5010", "6000"]
    assert (bank["debet"], bank["kredit"], bank["forandring"]) == ("0,50", "3,00", "-2,50")
    assert (costs["debet"], costs["kredit"], costs["saldo"]) == ("3,00", "0,50", "2,50")
    # A voucher with several rows in the interval is counted once.
    assert (costs["antal_verifikationer"], rent["saldo"]) == (2, "0,50")
    assert (empty["debet"], empty["kredit"], empty["saldo"]) == ("0,00", "0,00", "0,00")
    assert empty["antal_verifikationer"] == 0


def test_at_most_twenty_accounts_at_a_time(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    accounts = [str(5000 + n) for n in range(21)]
    assert len(ctx.balance(*accounts[:20])["poster"]) == 20
    assert ctx.refused("visa_saldo", konton=accounts).get("code") != "UNEXPECTED"


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("visa_saldo", {"konton": []}),
        ("visa_saldo", {"konton": ["501"]}),
        ("visa_saldo", {"konton": ["5010-"]}),
        ("visa_saldo", {"konton": ["5999-5000"]}),
        ("sok_verifikationer", {}),
        ("sok_verifikationer", {"belopp": "tolv kronor"}),
        ("sok_verifikationer", {"konto": "19"}),
        ("visa_verifikation", {"nummer": "12"}),
    ],
)
def test_what_makes_no_sense_is_refused(ctx: Ctx, tool: str, arguments: dict[str, object]) -> None:
    ctx.save(fetched("A1"))
    assert ctx.post("5010")["saldo"] == "100,00"
    assert ctx.refused(tool, **arguments).get("code") != "UNEXPECTED"


@pytest.mark.parametrize("day", [f"{THIS_YEAR - 1}-12-31", f"{THIS_YEAR + 1}-01-01"])
def test_a_day_outside_the_financial_year(ctx: Ctx, day: str) -> None:
    ctx.save(fetched("A1"))
    problem = ctx.refused("visa_saldo", konton=["5010"], till_och_med=day)
    assert problem.get("code") == "DATE_OUTSIDE_YEAR"


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("visa_saldo", {"konton": ["5010"]}),
        ("sok_verifikationer", {"text": "hyra"}),
        ("visa_verifikation", {"nummer": "A1"}),
    ],
)
def test_a_year_that_does_not_exist(ctx: Ctx, tool: str, arguments: dict[str, object]) -> None:
    ctx.save(fetched("A1"))
    problem = ctx.refused(tool, rakenskapsar=1999, **arguments)
    assert problem.get("code") == "UNKNOWN_YEAR"
    said = json.dumps(problem)
    assert str(THIS_YEAR - 1) in said
    assert str(THIS_YEAR) in said


def test_without_a_year_it_is_the_latest_that_has_begun(ctx: Ctx) -> None:
    ctx.save(
        fetched("A1", pair(5010, 100), year=LAST),
        fetched("A1", pair(5010, 200), year=NOW),
        fetched("A1", pair(5010, 400), year=NEXT),
        years=(LAST, NOW, NEXT),
    )
    answer = ctx.balance("5010")
    assert (answer["rakenskapsar"], answer["poster"][0]["saldo"]) == (THIS_YEAR, "2,00")
    assert ctx.show("A1")["rakenskapsar"] == THIS_YEAR
    assert ctx.post("5010", rakenskapsar=THIS_YEAR - 1)["saldo"] == "1,00"
    # A search looks in every year, and says which year each hit is in.
    hits = ctx.search(konto="5010")["traffar"]
    assert [hit["rakenskapsar"] for hit in hits] == [THIS_YEAR + 1, THIS_YEAR, THIS_YEAR - 1]
    of_last_year = ctx.search(konto="5010", rakenskapsar=THIS_YEAR - 1)["traffar"]
    assert [hit["rakenskapsar"] for hit in of_last_year] == [THIS_YEAR - 1]


def test_a_broken_and_an_extended_year_are_named_after_their_last_day(ctx: Ctx) -> None:
    extended = FinancialYear(
        date(2024, 3, 15), date(2025, 6, 30), CompanyForm.AB, YearDeviation.STARTED
    )
    broken = FinancialYear(date(2025, 7, 1), date(2026, 6, 30), CompanyForm.AB)
    ctx.save(
        fetched("A1", pair(5010, 100), year=extended, day=date(2024, 4, 1)),
        fetched("A2", pair(5010, 200), year=extended, day=date(2025, 4, 1)),
        fetched("A1", pair(5010, 400), year=broken, day=date(2025, 8, 1)),
        years=(extended, broken),
    )
    assert ctx.post("5010", rakenskapsar=2025)["saldo"] == "3,00"
    assert ctx.post("5010", rakenskapsar=2026)["saldo"] == "4,00"


def test_only_the_current_version_in_fortnox_counts(ctx: Ctx) -> None:
    ctx.save(fetched("A1", pair(5010, 100)), fetched("A2", pair(5010, 200)), complete=True)
    ctx.save(fetched("A1", pair(5010, 700), "Rättad hyra"), complete=True)
    post = ctx.post("5010")
    assert (post["saldo"], post["antal_verifikationer"]) == ("7,00", 1)
    assert ctx.found(konto="5010") == ["A1"]
    assert ctx.found(belopp="1,00") == []
    assert ctx.show("A1")["beskrivning"] == "Rättad hyra"


def test_a_number_that_never_existed(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    assert ctx.refused("visa_verifikation", nummer="A99").get("code") == "NOT_FOUND"


@pytest.mark.parametrize(
    ("arguments", "hits"),
    [
        ({"text": "MALMÖ hotell"}, ["A1"]),
        ({"text": "hotell frukost"}, ["A1"]),
        ({"text": "hotell taxi"}, []),
        ({"text": "10%"}, ["A2"]),
        ({"belopp": "1 200,00"}, ["A1"]),
        ({"belopp": "200,00"}, []),
        ({"konto": "1930"}, ["A2", "A1"]),
        ({"konto": "5800", "text": "lund"}, ["A2"]),
        ({"fran": f"{THIS_YEAR}-02-02"}, ["A2"]),
        ({"till": f"{THIS_YEAR}-02-01"}, ["A1"]),
        ({"fran": f"{THIS_YEAR}-02-01", "till": f"{THIS_YEAR}-03-01"}, ["A2", "A1"]),
    ],
)
def test_search(ctx: Ctx, arguments: dict[str, object], hits: list[str]) -> None:
    hotel = (debit(5800, 120000, "Frukost ingår"), credit(1930, 120000))
    ctx.save(
        fetched("A1", hotel, "Hotell Malmö", day=date(THIS_YEAR, 2, 1)),
        fetched("A2", pair(5800, 10000), "Hotell Lund, 10% rabatt", day=date(THIS_YEAR, 3, 1)),
    )
    assert ctx.found(**arguments) == hits
    assert ctx.search(**arguments)["antal"] == len(hits)


def test_a_search_says_which_year_it_is_about_also_without_hits(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    ctx.queue(approved())
    for words, hits in (("lokalhyra", 1), ("taxi", 0)):
        everywhere = ctx.search(text=words)
        assert (everywhere["rakenskapsar"], everywhere["antal"]) == ("alla", hits)
        this_year = ctx.search(text=words, rakenskapsar=THIS_YEAR)
        assert (this_year["rakenskapsar"], this_year["antal"]) == (THIS_YEAR, hits)
    [waiting] = ctx.search(text="städning")["pa_vag_till_fortnox"]
    assert waiting["rakenskapsar"] == THIS_YEAR


def test_zero_is_not_the_amount_of_the_empty_side_of_a_row(ctx: Ctx) -> None:
    ctx.save(fetched("A1"), fetched("A2", (debit(5010, 0), *pair(5410, 100))))
    ctx.queue(approved())
    answer = ctx.search(belopp="0,00")
    assert [hit["nummer"] for hit in answer["traffar"]] == ["A2"]
    assert answer["pa_vag_till_fortnox"] == []


def test_the_number_of_a_voucher_is_not_described_as_part_of_a_case(ctx: Ctx) -> None:
    [tool] = [tool for tool in ctx.claude.tools() if tool.name == "visa_verifikation"]
    described = tool.input_schema["properties"]["nummer"]["description"]
    assert "A12" in described
    assert "ärende" not in described


def test_what_is_on_its_way_is_searched_the_same_way_and_kept_apart(ctx: Ctx) -> None:
    ctx.save(fetched("A1", description="Städning mars"))
    ctx.queue(approved(description="Städning april"))
    ctx.queue(approved(pair(6250, 999), "Porto"))
    for arguments in (
        {"text": "städning"},
        {"belopp": "40,00"},
        {"konto": "5010", "belopp": "40,00"},
    ):
        answer = ctx.search(**arguments)
        [waiting] = answer["pa_vag_till_fortnox"]
        assert (waiting["beskrivning"], waiting["bokforingsdag"]) == (
            "Städning april",
            (NOW.start + timedelta(days=50)).isoformat(),
        )
    answer = ctx.search(text="städning")
    assert ([hit["nummer"] for hit in answer["traffar"]], answer["antal"]) == (["A1"], 1)
    assert ctx.search(konto="6250", belopp="40,00")["pa_vag_till_fortnox"] == []
    assert ctx.search(text="städning", rakenskapsar=THIS_YEAR - 1)["pa_vag_till_fortnox"] == []


def test_what_is_on_its_way_belongs_to_its_year(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    ctx.queue(approved(day=LAST.start + timedelta(days=50)))
    assert ctx.post("5010")["pa_vag_till_fortnox"]["belopp"] == "0,00"
    before = ctx.post("5010", rakenskapsar=THIS_YEAR - 1)
    assert (before["saldo"], before["pa_vag_till_fortnox"]["belopp"]) == ("0,00", "40,00")


def test_the_last_day_also_limits_what_is_on_its_way(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    ctx.queue(approved())
    day = NOW.start + timedelta(days=50)
    waiting = [
        ctx.post("5010", till_och_med=until.isoformat())["pa_vag_till_fortnox"]["belopp"]
        for until in (day - timedelta(days=1), day)
    ]
    assert waiting == ["0,00", "40,00"]


def test_a_voucher_that_has_been_fetched_is_no_longer_on_its_way(ctx: Ctx) -> None:
    ctx.save(fetched("A1"))
    entry = ctx.queue(approved())
    ctx.confirm(entry, "A2")
    assert ctx.post("5010")["pa_vag_till_fortnox"]["belopp"] == "40,00"
    ctx.save(fetched("A2", pair(5010, 4000), "Städning"))
    post = ctx.post("5010")
    assert (post["saldo"], post["pa_vag_till_fortnox"]["antal_verifikationer"]) == ("140,00", 0)
    assert ctx.search(text="städning")["pa_vag_till_fortnox"] == []


# --- Invariants ---

# Few accounts, so that several vouchers meet on the same one. Both ends of the
# income statement and of the balance sheet are there.
ACCOUNTS = (1000, 1930, 2999, 3000, 4010, 5010, 5410, 5999, 8999)
POSTINGS = st.lists(
    st.tuples(st.sampled_from(ACCOUNTS), st.sampled_from(ACCOUNTS), st.integers(1, 10**12)),
    min_size=1,
    max_size=5,
)


def rows_of(posting: tuple[int, int, int]) -> tuple[VoucherRow, ...]:
    account, counter, ore = posting
    return pair(account, ore, counter)


@settings(max_examples=15, deadline=None)
@for_all(booked=POSTINGS, waiting=POSTINGS)
def test_amounts_are_sums_and_what_is_on_its_way_never_changes_them(
    server: Server,
    booked: list[tuple[int, int, int]],
    waiting: list[tuple[int, int, int]],
) -> None:
    ctx = new_company(server)
    ctx.save(*(fetched(f"A{n}", rows_of(p)) for n, p in enumerate(booked, 1)))
    singles = [str(account) for account in ACCOUNTS if 5000 <= account <= 5999]
    asked = ["5000-5999", *singles, "1000-2999", "3000-8999"]

    def amounts() -> list[tuple[list[str], int]]:
        """Debit, credit and amount of each post, and its number of vouchers."""
        return [
            (
                [post["debet"], post["kredit"], post.get("saldo", post.get("forandring"))],
                post["antal_verifikationer"],
            )
            for post in ctx.balance(*asked)["poster"]
        ]

    before = amounts()
    interval, *accounts, balance_sheet, income = [values for values, _ in before]

    # The amount of an interval is the sum of the amounts of its accounts.
    for column in range(3):
        assert Money.parse(interval[column]) == sum(
            (Money.parse(each[column]) for each in accounts), ZERO
        )
    # All accounts add up to zero.
    assert Money.parse(balance_sheet[2]) + Money.parse(income[2]) == ZERO
    # And the amounts are those of the vouchers in the copy.
    total = sum((ore for account, _, ore in booked if 5000 <= account <= 5999), 0)
    total -= sum((ore for _, counter, ore in booked if 5000 <= counter <= 5999), 0)
    assert interval[2] == str(Money(total))

    for posting in waiting:
        ctx.queue(approved(rows_of(posting)))
    assert amounts() == before
