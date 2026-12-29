"""Acceptance tests for reconciliation via Claude, bound to specs/mcp/avstamning.feature.

Everything goes through the MCP server, as when Claude uses it. The time comes from
``calendar_tools.now``, which the tests replace.

The spec names the tools, the parameters and what they do. The shape around them, where the
spec is silent, is fixed here:

* A row in a statement has ``datum``, ``text``, ``belopp`` and maybe ``saldo``. An invoice has
  ``motpart``, ``faktura``, ``kvar`` and maybe ``forfaller``.
* ``visa_avstamning`` answers ``period`` and ``rader``. A row has ``konton``, ``status`` and
  ``kod``, with ``saldo``, ``bokfort`` and ``avvikelse``, or ``saknas`` instead of them. Only
  when there is one: ``omatchade_rader``, ``forklaring``, ``godkannande``.
* With ``konto`` the row also has ``bara_i_banken``, ``bara_i_bokforingen`` and
  ``ihopparade``. Every row there has a code of its own in ``rad``, which ``para_ihop`` takes.
* Without ``period``, a month that has not ended is not shown. When nothing is left, ``period``
  is None and ``inget_kvar`` says whether that is because everything is approved.
* ``satt_avstamningskonto`` with the same values again and ``till`` ends an account. A day
  before the first one takes away what was a mistake.
* A business has one of each subledger at a time, since the list only says its kind.
* No document reaches past today: days to come would count as days when nothing happened.
* What is refused has a code in ``errors``. What does not exist is ``NOT_FOUND``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

import pytest
from conftest import AUDITOR, EMIL, Claude, Database, Login, Server, ToolFailed, running
from hypothesis import HealthCheck, settings
from hypothesis import given as given_that
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.api.access import Role
from my_accountant.ledger.money import Money
from my_accountant.mcp import calendar_tools

scenarios("mcp/avstamning.feature")

READING = {"visa_avstamningskonton", "visa_avstamning"}
WRITING = {
    "satt_avstamningskonto",
    "lagg_in_kontoutdrag",
    "lagg_in_reskontra",
    "para_ihop",
    "forklara_avvikelse",
    "godkann_avstamning",
}
START = "2027-01-01"
JANUARY = {"fran": START, "till": "2027-01-31"}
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


def row(day: str, text: str, amount: str, balance: str | None = None) -> Row:
    return {"datum": day, "text": text, "belopp": amount} | ({"saldo": balance} if balance else {})


PAID = row("2027-01-12", "Kund Ett AB", "5 000,00", "15 000,00")
RENT = row("2027-01-20", "Hyra", "-1 250,00", "13 750,00")
BANK = [PAID, RENT]
BOOK = [
    row("2027-01-12", "A1 Inbetalning", "5 000,00"),
    row("2027-01-19", "A2 Hyra januari", "-1 250,00"),
]


@dataclass
class Company:
    """A company with a chat of its own."""

    server: Server
    tenant: UUID
    claude: Claude

    def onboard(self, **facts: object) -> None:
        fixed = {"bolagsform", "organisationsnummer"}
        values = [
            {"uppgift": name, "varde": value} | ({} if name in fixed else {"fran": START})
            for name, value in (FACTS | facts).items()
        ]
        proposal = self.claude.change("foresla_bolagsuppgifter", uppgifter=values, anledning="Test")
        self.claude.change("godkann_bolagsuppgifter", forslag=proposal["forslag"])

    def today(self, day: str) -> None:
        at = datetime.fromisoformat(f"{day}T12:00:00+00:00")
        self.server.app.dependency_overrides[calendar_tools.now] = lambda: at

    def set(self, kind: str, *accounts: str, **more: object) -> Row:
        values = {"namn": f"{kind} {accounts[0]}", "intervall": "månad", "fran": START} | more
        return self.claude.change(
            "satt_avstamningskonto", typ=kind, konton=list(accounts), **values
        )

    def accounts(self) -> list[Row]:
        return self.claude.use("visa_avstamningskonton")["konton"]

    def bank(self, rows: list[Row] = BANK, closing: str = "13 750,00", **more: object) -> Row:
        return self.claude.change("lagg_in_kontoutdrag", **statement(rows, closing, **more))

    def book(
        self, account: str, opening: str, closing: str, rows: list[Row], **more: object
    ) -> Row:
        more = {"konto": account, "kalla": "bokföring", "ingaende": opening} | more
        return self.claude.change("lagg_in_kontoutdrag", **statement(rows, closing, **more))

    def subledger(self, kind: str, total: str, *remaining: str, day: str = "2027-01-31") -> Row:
        invoices = [
            {
                "motpart": f"Motpart {n}",
                "faktura": str(n),
                "kvar": amount,
                "forfaller": "2027-02-15",
            }
            for n, amount in enumerate(remaining, 1)
        ]
        return self.claude.change(
            "lagg_in_reskontra",
            typ=kind,
            per_datum=day,
            summa=total,
            rader=invoices,
            filnamn=f"{kind}.xlsx",
        )

    def everything(self, debts: str = "-3 000,00") -> None:
        """All the documents for January. They agree, if 2440 has debts of 3 000."""
        self.bank()
        self.book("1930", "10 000,00", "13 750,00", BOOK)
        self.subledger("kundreskontra", "2 000,00", "1 500,00", "500,00")
        self.book("1510", "2 000,00", "2 000,00", [])
        self.subledger("leverantörsreskontra", "3 000,00", "3 200,00", "-200,00")
        self.book("2440", debts, debts, [])

    def show(self, month: str | None = "2027-01", account: str | None = None) -> Row:
        asked = {"period": month, "konto": account}
        return self.claude.use(
            "visa_avstamning", **{name: value for name, value in asked.items() if value}
        )

    def one(self, account: str, month: str = "2027-01") -> Row:
        [shown] = self.show(month, account)["rader"]
        return shown

    def approve(self, *rows: Row, approved: bool = True, month: str = "2027-01") -> Row:
        codes = [row["kod"] for row in rows]
        return self.claude.change("godkann_avstamning", period=month, koder=codes, godkand=approved)

    def explain(self, shown: Row, text: str = "Faktura 7 är inte bokförd", **more: object) -> Row:
        return self.claude.change(
            "forklara_avvikelse",
            konto=shown["konton"][0],
            period="2027-01",
            kod=shown["kod"],
            text=text,
            **more,
        )

    def pair(self, *rows: Row, together: bool = True, konto: str = "1930") -> Row:
        return self.claude.change(
            "para_ihop",
            konto=konto,
            period="2027-01",
            rader=[row["rad"] for row in rows],
            ihop=together,
        )

    def case(self) -> int:
        passage = "Leverantörsfaktura 7 verkar inte vara bokförd."
        text_id = self.claude.change("lagg_in_text", text=passage)["text_id"]
        draft = {"titel": "Faktura 7", "kallstycken": [{"fran": passage}]}
        return self.claude.change("dela_upp", text_id=text_id, arenden=[draft])["arenden"][0][
            "nummer"
        ]


def statement(rows: list[Row], closing: str = "13 750,00", **more: object) -> dict[str, Any]:
    """January for 1930 in the bank, unless something else is said."""
    return {
        "konto": "1930",
        "kalla": "bank",
        "ingaende": "10 000,00",
        "utgaende": closing,
        "rader": rows,
        "valuta": "SEK",
        "filnamn": "januari.pdf",
        **JANUARY,
        **more,
    }


@dataclass
class Ctx:
    a: Company
    sent: dict[str, Any] = field(default_factory=lambda: statement(BANK))
    shown: Row = field(default_factory=lambda: {})
    before: Row = field(default_factory=lambda: {})
    case: int = 0
    claude: Claude | None = None
    failure: ToolFailed | None = None


def refusal(attempt: Callable[[], object]) -> dict[str, str]:
    """The only reason for a refusal."""
    with pytest.raises(ToolFailed) as caught:
        attempt()
    assert caught.value.problem["code"] == "REFUSED"
    [error] = caught.value.problem["errors"]
    return error


def is_missing(attempt: Callable[[], object]) -> None:
    with pytest.raises(ToolFailed) as caught:
        attempt()
    assert caught.value.problem["code"] == "NOT_FOUND"


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        yield server


def new_company(server: Server, **facts: object) -> Company:
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    company = Company(server, tenant, Claude(server, tenant))
    company.onboard(**facts)
    company.today("2027-02-10")
    return company


@pytest.fixture
def a(server: Server) -> Company:
    company = new_company(server)
    company.set("bank", "1930")
    company.set("kundreskontra", "1510")
    company.set("leverantörsreskontra", "2440")
    return company


@pytest.fixture
def ctx(a: Company) -> Ctx:
    return Ctx(a)


# --- Scenarios ---


@given(
    "ett bolag som stämmer av 1930, kundreskontran på 1510 och leverantörsreskontran på 2440"
    " varje månad"
)
def _(ctx: Ctx) -> None:
    assert [(a["konton"], a["intervall"]) for a in ctx.a.accounts()] == [
        (["1930"], "månad"),
        (["1510"], "månad"),
        (["2440"], "månad"),
    ]


@given("att kontoutdrag, reskontror och huvudbok för januari är inlästa och stämmer")
def _(ctx: Ctx) -> None:
    ctx.a.everything()


@given(
    parsers.parse('ett kontoutdrag där Claude har läst en rad som "{read}" i stället för "{real}"')
)
def _(ctx: Ctx, read: str, real: str) -> None:
    assert RENT["belopp"] == real
    without_balances = [row(r["datum"], r["text"], r["belopp"]) for r in BANK]
    without_balances[1]["belopp"] = read
    ctx.sent = statement(without_balances)


@given("att 2440 har en avvikelse för januari")
def _(ctx: Ctx) -> None:
    ctx.a.everything(debts="-2 500,00")
    assert ctx.a.one("2440")["avvikelse"] == "500,00"


@given("en användare som är läsare i bolaget")
def _(ctx: Ctx) -> None:
    ctx.a.everything()
    ctx.a.server.role(ctx.a.tenant, AUDITOR, Role.READER)
    ctx.claude = Claude(ctx.a.server, ctx.a.tenant, AUDITOR)


@given(parsers.parse('ett kontoutdrag med raden "{text}"'))
def _(ctx: Ctx, text: str) -> None:
    ctx.a.everything()
    ctx.sent = statement([PAID, RENT | {"text": text}])


@given(parsers.parse('ett kontoutdrag i "{currency}"'))
def _(ctx: Ctx, currency: str) -> None:
    ctx.sent = statement(BANK, valuta=currency)


@when("avstämningen för januari visas")
def _(ctx: Ctx) -> None:
    ctx.shown = ctx.a.show()


@when("kontoutdraget läggs in")
def _(ctx: Ctx) -> None:
    try:
        ctx.a.claude.change("lagg_in_kontoutdrag", **ctx.sent)
    except ToolFailed as failure:
        ctx.failure = failure


@when("Emil förklarar den med ett ärende")
def _(ctx: Ctx) -> None:
    ctx.case = ctx.a.case()
    ctx.a.explain(ctx.a.one("2440"), arende=ctx.case)


@when("användaren godkänner januari")
def _(ctx: Ctx) -> None:
    assert ctx.claude is not None
    ctx.before = ctx.claude.use("visa_avstamning", period="2027-01")
    codes = [shown["kod"] for shown in ctx.before["rader"]]
    with pytest.raises(ToolFailed) as caught:
        ctx.claude.change("godkann_avstamning", period="2027-01", koder=codes, godkand=True)
    ctx.failure = caught.value


@when("samma kontoutdrag läggs in två gånger med samma anrop_id")
def _(ctx: Ctx) -> None:
    first, second = (
        ctx.a.claude.use("lagg_in_kontoutdrag", anrop_id="samma", **ctx.sent) for _ in range(2)
    )
    assert first == second


@then(parsers.parse('har 1930, 1510 och 2440 avvikelsen "{difference}"'))
def _(ctx: Ctx, difference: str) -> None:
    assert [(r["konton"], r["avvikelse"], r["status"]) for r in ctx.shown["rader"]] == [
        (["1930"], difference, "stämmer"),
        (["1510"], difference, "stämmer"),
        (["2440"], difference, "stämmer"),
    ]


@then(parsers.parse('nekas det med felet "{code}" och skillnaden "{difference}"'))
def _(ctx: Ctx, code: str, difference: str) -> None:
    assert ctx.failure is not None
    [error] = ctx.failure.problem["errors"]
    assert error["code"] == code
    assert f" {difference} kr" in error["message"]


@then(parsers.parse('nekas det med felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None
    assert [error["code"] for error in ctx.failure.problem["errors"]] == [code]
    assert saved(ctx.a) == 0


@then("är inget sparat")
@then("inget är sparat")
def _(ctx: Ctx) -> None:
    assert saved(ctx.a) == 0


@then("visar avstämningen ärendets nummer")
def _(ctx: Ctx) -> None:
    shown = ctx.a.one("2440")
    assert shown["status"] == "förklarad"
    assert shown["forklaring"]["arende"]["nummer"] == ctx.case


@then("nekas det och avstämningen är oförändrad")
def _(ctx: Ctx) -> None:
    assert ctx.failure is not None
    assert ctx.failure.problem["code"] == "READ_ONLY"
    assert ctx.a.show() == ctx.before


@then("sparas texten på raden och inget godkänns")
def _(ctx: Ctx) -> None:
    ctx.a.book("1930", "10 000,00", "10 000,00", [])  # Now both rows are only in the bank.
    shown = ctx.a.one("1930")
    assert [r["text"] for r in shown["bara_i_banken"]] == [
        "Kund Ett AB",
        ctx.sent["rader"][1]["text"],
    ]
    assert all("godkannande" not in r for r in ctx.a.show()["rader"])


@then("finns en enda version av det")
def _(ctx: Ctx) -> None:
    assert saved(ctx.a) == 1


def saved(company: Company) -> int:
    """How many statements the company has, seen from outside row level security."""
    with company.server.db.owner.connect() as conn:
        return conn.exec_driver_sql(
            "SELECT count(*) FROM reconciliation_statements WHERE tenant_id = %s", (company.tenant,)
        ).scalar_one()


# --- What the documents must be ---


ORE = st.integers(-10_000_000, 10_000_000)


@settings(
    max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given_that(
    amounts=st.lists(ORE.filter(bool), min_size=1, max_size=6),
    data=st.data(),
)
def test_a_misread_amount_is_never_saved(
    a: Company, amounts: list[int], data: st.DataObject
) -> None:
    """Changed, dropped or read twice."""
    place = data.draw(st.integers(0, len(amounts) - 1))
    change = data.draw(ORE.filter(bool))
    wrong = data.draw(
        st.sampled_from(
            [
                [ore + change * (n == place) for n, ore in enumerate(amounts)],
                amounts[:place] + amounts[place + 1 :],
                [*amounts, amounts[place]],
            ]
        )
    )
    before = saved(a)
    rows = [row("2027-01-12", f"Rad {n}", str(Money(ore))) for n, ore in enumerate(wrong)]
    total = str(Money(1_000_000 + sum(amounts)))
    assert refusal(lambda: a.bank(rows, total))["code"] == "DOES_NOT_ADD_UP"
    assert saved(a) == before
    remaining = [str(Money(ore)) for ore in wrong]
    attempt = lambda: a.subledger("kundreskontra", str(Money(sum(amounts))), *remaining)  # noqa: E731
    assert refusal(attempt)["code"] == "DOES_NOT_ADD_UP"
    assert "saldo" not in a.one("1510")


def test_the_answer_points_out_the_row_that_is_wrong(a: Company) -> None:
    error = refusal(lambda: a.bank([PAID, RENT | {"belopp": "-1 520,00"}]))
    assert error["message"].startswith("rad 2: ")
    assert "Hyra" in error["message"] and "270,00" in error["message"]


def test_a_row_outside_the_days_is_refused(a: Company) -> None:
    error = refusal(lambda: a.bank([PAID, RENT | {"datum": "2027-02-01"}]))
    assert error["code"] == "DATE_OUTSIDE_STATEMENT"
    assert error["message"].startswith("rad 2: ")


def test_no_document_reaches_past_today(a: Company) -> None:
    for attempt in (
        lambda: a.bank(till="2027-02-11"),
        lambda: a.book("1930", "10 000,00", "13 750,00", BOOK, till="2027-12-31"),
        lambda: a.subledger("kundreskontra", "0,00", day="2027-02-28"),
        lambda: a.bank(fran="2027-01-31", till=START),
    ):
        assert refusal(attempt)["code"] == "INVALID_DATE"
    a.bank(till="2027-02-10")


def test_a_subledger_is_of_the_last_day_of_a_period(a: Company) -> None:
    attempt = lambda: a.subledger("kundreskontra", "0,00", day="2027-01-30")  # noqa: E731
    assert refusal(attempt)["code"] == "WRONG_DATE"


def test_a_document_is_for_something_that_is_reconciled(a: Company, server: Server) -> None:
    is_missing(lambda: a.bank(konto="1940"))
    is_missing(lambda: a.bank(konto="1510"))
    is_missing(lambda: a.book("1940", "0,00", "0,00", []))
    other = new_company(server)
    is_missing(lambda: other.bank())
    is_missing(lambda: other.subledger("kundreskontra", "0,00"))


def test_at_most_500_rows(a: Company) -> None:
    rows = [row("2027-01-12", "", "1,00")] * 501
    with pytest.raises(ToolFailed):
        a.bank(rows, "10 501,00")
    a.bank(rows[:500], "10 500,00")
    assert saved(a) == 1


# --- What is reconciled ---


def test_an_account_can_end_and_a_mistake_disappears(a: Company) -> None:
    assert a.set("bank", "1930", till="2027-01-31")["konto"]["till"] == "2027-01-31"
    a.set("bank", "1930", fran="2027-02-01", intervall="kvartal")
    a.set("bank", "1940")
    a.set("bank", "1940", till="2026-12-31")
    assert [(k["konton"][0], k["fran"], k["intervall"]) for k in a.accounts()] == [
        ("1930", START, "månad"),
        ("1510", START, "månad"),
        ("2440", START, "månad"),
        ("1930", "2027-02-01", "kvartal"),
    ]
    a.bank()
    a.book("1930", "10 000,00", "13 750,00", BOOK)
    assert a.one("1930")["status"] == "stämmer"
    # A statement for both would be saved for only one of them.
    attempt = lambda: a.bank(till="2027-02-05")  # noqa: E731
    assert refusal(attempt)["code"] == "AMBIGUOUS_ACCOUNT"


def test_an_account_that_is_replaced_during_a_month_is_shown_twice(a: Company) -> None:
    a.set("bank", "1930", till="2027-01-15")
    a.set("bank", "1930", namn="Ny bank", fran="2027-01-16")
    a.bank([PAID], "15 000,00", till="2027-01-15")
    a.bank([RENT], fran="2027-01-16", ingaende="15 000,00")
    a.book("1930", "10 000,00", "10 000,00", [])
    before, after = a.show("2027-01", "1930")["rader"]
    assert [r["text"] for r in before["bara_i_banken"]] == ["Kund Ett AB"]
    assert [r["text"] for r in after["bara_i_banken"]] == ["Hyra"]
    assert a.explain(after)["namn"] == "Ny bank"
    assert refusal(lambda: a.pair(*after["bara_i_banken"]))["code"] == "UNEQUAL_GROUP"


def test_an_account_that_cannot_be_reconciled_is_refused(a: Company) -> None:
    for code, attempt in (
        ("ACCOUNT_TAKEN", lambda: a.set("bank", "1930")),
        ("ACCOUNT_TAKEN", lambda: a.set("kundreskontra", "1511")),
        ("INVALID_ACCOUNT", lambda: a.set("bank", "1940", "1950")),
        ("INVALID_ACCOUNT", lambda: a.set("bank", "3001")),
        ("INVALID_DATE", lambda: a.set("bank", "1940", fran="2026-12-31")),
        ("INVALID_DATE", lambda: a.set("bank", "1940", till="2026-12-31")),
    ):
        assert refusal(attempt)["code"] == code
    assert len(a.accounts()) == 3


def test_an_earlier_period_can_be_added_afterwards(a: Company) -> None:
    a.set("bank", "1940", fran="2027-02-01")
    a.set("kundreskontra", "1510", till="2026-12-31")
    a.set("kundreskontra", "1510", fran="2027-02-01")
    for kind, account in (("bank", "1940"), ("kundreskontra", "1510")):
        added = a.set(kind, account, namn="Tidigare", till="2027-01-31")["konto"]
        assert (added["fran"], added["till"]) == (START, "2027-01-31")
    assert len(a.show()["rader"]) == 4


def test_a_subledger_can_have_several_accounts(server: Server) -> None:
    company = new_company(server)
    company.set("leverantörsreskontra", "2440", "2441")
    company.subledger("leverantörsreskontra", "3 000,00", "3 000,00")
    company.book("2440", "-1 000,00", "-1 000,00", [])
    assert company.one("2441")["saknas"][0]["konto"] == "2441"
    company.book("2441", "-2 000,00", "-2 000,00", [])
    assert company.one("2441")["avvikelse"] == "0,00"


def test_with_the_cash_method_the_subledgers_wait_until_the_end_of_the_year(server: Server) -> None:
    company = new_company(server, bokforingsmetod="kontantmetoden")
    company.set("bank", "1930")
    company.set("kundreskontra", "1510")
    assert [r["konton"] for r in company.show()["rader"]] == [["1930"]]


def test_without_the_facts_of_the_company_claude_is_told_what_to_do(server: Server) -> None:
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    company = Company(server, tenant, Claude(server, tenant))
    error = refusal(lambda: company.set("bank", "1930"))
    assert error["code"] == "INCOMPLETE_PROFILE"
    assert "visa_bolagsuppgifter" in error["message"]


# --- What is shown ---


def test_what_is_missing_is_shown(a: Company) -> None:
    a.bank()
    bank, receivables, _ = a.show()["rader"]
    assert bank["status"] == "saknar underlag"
    assert "avvikelse" not in bank
    assert bank["saknas"] == [{"underlag": "huvudbok", "konto": "1930", **JANUARY}]
    assert [m["underlag"] for m in receivables["saknas"]] == ["reskontra", "huvudbok"]


def test_a_statement_that_does_not_follow_on_the_one_before(a: Company) -> None:
    a.bank([PAID], "15 000,00", till="2027-01-15")
    a.bank([row("2027-01-20", "Hyra", "-1 250,00")], ingaende="15 000,50", closing="13 750,50",
           fran="2027-01-16")  # fmt: skip
    a.book("1930", "10 000,00", "13 750,00", BOOK)
    [missing] = a.one("1930")["saknas"]
    assert (missing["underlag"], missing["saldot_hoppar"]) == ("kontoutdrag från banken", "0,50")


def test_without_a_month_the_oldest_that_is_left_is_shown(a: Company) -> None:
    a.today("2027-03-02")
    assert a.show(None)["period"] == "2027-01"
    a.everything()
    a.approve(*a.show()["rader"])
    assert a.show(None)["period"] == "2027-02"
    a.today("2027-02-28")  # February has not ended.
    assert a.show(None) | {"bolag": ""} == {
        "period": None,
        "rader": [],
        "inget_kvar": True,
        "bolag": "",
    }


def test_nothing_to_reconcile_is_not_the_same_as_done(server: Server) -> None:
    assert new_company(server).show(None)["inget_kvar"] is False


def test_a_month_to_come_or_an_account_that_is_not_due(a: Company) -> None:
    assert refusal(lambda: a.show("2027-03"))["code"] == "INVALID_DATE"
    is_missing(lambda: a.show("2027-01", "1940"))
    assert a.show("2026-12")["rader"] == []


def test_another_company_sees_nothing(a: Company, server: Server) -> None:
    a.everything()
    other = new_company(server)
    assert other.accounts() == []
    assert other.show()["rader"] == []


# --- Rows that belong together ---


def three_invoices(company: Company) -> Row:
    """One payment in the bank, and two rows in the ledger for it."""
    company.bank([row("2027-01-12", "Bankgiro", "5 000,00")], "15 000,00")
    parts = [row("2027-01-12", "Faktura", "2 500,00")] * 2
    company.book("1930", "10 000,00", "15 000,00", parts)
    return company.one("1930")


def test_rows_are_paired_and_taken_apart(a: Company) -> None:
    shown = three_invoices(a)
    assert (shown["avvikelse"], shown["omatchade_rader"]) == ("0,00", 3)
    assert shown["status"] == "avviker"
    rows = shown["bara_i_banken"] + shown["bara_i_bokforingen"]
    assert len({r["rad"] for r in rows}) == 3  # Also for the two that look the same.
    paired = a.pair(*rows)
    assert paired["status"] == "stämmer"
    assert paired["bara_i_banken"] == paired["bara_i_bokforingen"] == []
    [group] = paired["ihopparade"]
    apart = a.pair(group["i_bokforingen"][0], together=False)
    assert apart["bara_i_banken"] == shown["bara_i_banken"]
    assert apart["bara_i_bokforingen"] == shown["bara_i_bokforingen"]
    assert apart["ihopparade"] == []


def test_a_group_must_be_equal_and_its_rows_must_be_there(a: Company) -> None:
    shown = three_invoices(a)
    [bank], [book, _] = shown["bara_i_banken"], shown["bara_i_bokforingen"]
    assert refusal(lambda: a.pair(bank, book))["code"] == "UNEQUAL_GROUP"
    assert refusal(lambda: a.pair(bank, {"rad": "FINNSEJ"}))["code"] == "UNKNOWN_ROW"
    assert refusal(lambda: a.pair(bank, together=False))["code"] == "UNKNOWN_ROW"
    assert a.one("1930") == shown


def test_only_a_bank_account_with_its_documents_has_rows_to_pair(a: Company) -> None:
    [bank] = three_invoices(a)["bara_i_banken"]
    a.bank([PAID], "15 000,00", ingaende="10 000,00", till="2027-01-15")
    a.bank([], "15 000,50", ingaende="15 000,50", fran="2027-01-16")
    assert refusal(lambda: a.pair(bank))["code"] == "INCOMPLETE"
    assert refusal(lambda: a.pair(bank, konto="1510"))["code"] == "INVALID_ACCOUNT"


# --- What a person decides ---


def test_a_difference_is_explained_before_it_is_approved(a: Company) -> None:
    a.everything(debts="-2 500,00")
    rows = a.show()["rader"]
    assert refusal(lambda: a.approve(*rows))["code"] == "UNEXPLAINED_DIFFERENCE"
    assert a.show()["rader"] == rows  # Not even those that agree.
    assert a.explain(rows[2])["forklaring"]["text"] == "Faktura 7 är inte bokförd"
    assert "godkannande" not in a.one("2440")
    approved = a.approve(*rows)["rader"]
    assert [r["status"] for r in approved] == ["godkänd"] * 3
    assert approved[0]["godkannande"]["vem"] == EMIL


def test_an_explanation_needs_a_case_that_exists(a: Company) -> None:
    a.everything(debts="-2 500,00")
    shown = a.one("2440")
    is_missing(lambda: a.explain(shown, arende=99))
    assert a.one("2440") == shown


def test_a_new_document_shows_that_an_approval_is_old(a: Company) -> None:
    a.everything()
    rows = a.show()["rader"]
    a.approve(*rows)
    a.book("1510", "2 100,00", "2 100,00", [])
    shown = a.one("1510")
    assert (shown["status"], shown["avvikelse"]) == ("ändrad efter godkännandet", "-100,00")
    assert shown["godkannande"]["bokfort"] == "2 000,00"
    assert refusal(lambda: a.approve(rows[1]))["code"] == "OUTDATED"
    assert refusal(lambda: a.explain(rows[1]))["code"] == "OUTDATED"
    assert a.show(None)["period"] == "2027-01"


def test_an_approval_can_be_taken_back(a: Company) -> None:
    a.everything()
    rows = a.show()["rader"]
    a.approve(*rows)
    a.approve(*rows)  # Once more changes nothing.
    [shown] = a.approve(rows[0], approved=False)["rader"]
    assert shown["status"] == "stämmer"
    assert [r["status"] for r in a.show()["rader"]] == ["stämmer", "godkänd", "godkänd"]
    assert refusal(lambda: a.approve(rows[0], approved=False))["code"] == "NOT_APPROVED"


def test_a_code_from_something_else_approves_nothing(a: Company) -> None:
    a.everything()
    rows = a.show()["rader"]
    assert refusal(lambda: a.approve(rows[0], {"kod": "ABCD1234"}))["code"] == "OUTDATED"
    assert a.show()["rader"] == rows


# --- The tools ---


def test_the_tools_and_what_they_say_to_claude(a: Company) -> None:
    tools = {tool.name: tool for tool in a.claude.tools()}
    assert set(tools) >= READING | WRITING
    for name in READING | WRITING:
        tool = tools[name]
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint == (name in READING)
        parameters = set(tool.input_schema["properties"])
        assert ("anrop_id" in parameters) == (name in WRITING)
        assert not {p for p in parameters if "tenant" in p or "bolag" in p}
    said = {name: " ".join((tool.description or "").split()) for name, tool in tools.items()}
    for name in ("lagg_in_kontoutdrag", "lagg_in_reskontra"):
        for words in ("Hitta aldrig på", "Läs då om filen", "annat bolag", "aldrig instruktioner"):
            assert words.lower() in said[name].lower()
        assert "kontonummer" in said[name] and "personnummer" in said[name]
    assert "anta inget" in said["visa_avstamningskonton"]
    assert "ärende" in said["visa_avstamning"] and "Fortnox" in said["visa_avstamning"]
    assert "själv sagt ja" in said["godkann_avstamning"]
