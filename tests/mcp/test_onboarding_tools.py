"""Acceptance tests for the facts about a company, bound to specs/mcp/onboarding.feature.

Everything goes through the MCP server, as when Claude uses it. The tools:

* ``visa_bolagsuppgifter()``: ``version`` (0 without a profile), ``uppgifter`` with only what
  has a value, and ``saknas`` with ``uppgift``, ``fraga``, ``obligatorisk``, ``svar`` (the
  possible answers, or None) and ``behover_startdatum``. For a sole trader the number is a
  personal number, which is never asked for: ``fraga`` is None and ``laggs_in`` says how it is
  entered. When it has been, ``uppgifter`` only says ``inlagt``. What changes over time is a list of
  ``fran`` and ``varde``, oldest first. The rest are plain values.
* ``foresla_bolagsuppgifter(uppgifter, anledning)``: ``uppgifter`` is a list of ``uppgift``,
  ``varde`` and, for what changes over time, ``fran``. The answer has ``forslag`` (an id),
  ``bygger_pa_version`` and ``andringar`` with ``uppgift``, ``gammalt``, ``nytt`` and ``fran``.
* ``godkann_bolagsuppgifter(forslag)``: ``version`` and ``uppgifter``, as they are now.

An error from the profile has its code and the Swedish name of the fact in ``errors``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from conftest import AUDITOR, EMIL, Claude, Database, Login, Server, ToolFailed, running
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.api.access import Role

scenarios("mcp/onboarding.feature")

TEMPLATE = Path(__file__).resolve().parents[2] / "regelverk" / "foretagsprofil.md"
START = "2026-01-01"

# The names that Claude sees, and the ``Kod`` of the template.
NAMES = {
    "bolagsform": "company_form",
    "organisationsnummer": "organisation_number",
    "rakenskapsarets_sista_manad": "year_end_month",
    "bokforingsmetod": "accounting_method",
    "momsperiod": "vat_period",
    "senarelaggning": "booking_deferral",
    "nettoomsattning": "normal_turnover",
    "arbetsgivare": "is_employer",
    "preliminarskatt": "has_preliminary_tax",
    "eu_handel": "eu_trade",
    "over_40_mnkr": "large_taxpayer",
    "bransch": "industry",
    "om_bolaget": "notes",
}
FIXED = {"bolagsform", "organisationsnummer", "bransch", "om_bolaget"}
OPTIONAL = {"bransch", "om_bolaget"}
PERSONAL_NUMBER = "850101-1236"
COMPLETE: dict[str, object] = {
    "bolagsform": "aktiebolag",
    "organisationsnummer": "556000-0001",
    "rakenskapsarets_sista_manad": 12,
    "bokforingsmetod": "faktureringsmetoden",
    "momsperiod": "kvartal",
    "senarelaggning": "månad",
    "nettoomsattning": "900 000,00",
    "arbetsgivare": True,
    "preliminarskatt": True,
    "eu_handel": False,
    "over_40_mnkr": False,
}


def facts(without: str = "", **values: object) -> list[dict[str, object]]:
    """The facts of a first profile, as Claude sends them."""
    return [
        {"uppgift": name, "varde": value} | ({} if name in FIXED else {"fran": START})
        for name, value in (COMPLETE | values).items()
        if name != without
    ]


def shown(**values: object) -> dict[str, object]:
    """The same facts, as Claude gets them back."""
    return {
        name: value if name in FIXED else [{"fran": START, "varde": value}]
        for name, value in (COMPLETE | values).items()
    }


MONTHLY_VAT = {"uppgift": "momsperiod", "varde": "månad", "fran": "2027-07-01"}


def template() -> dict[str, dict[str, str]]:
    """The lines of every field in the template, by its ``Kod``."""
    sections = TEMPLATE.read_text(encoding="utf-8").split("\n### ")[1:]
    found = [dict(re.findall(r"^([^:\n]+): (.+)$", s, re.MULTILINE)) for s in sections]
    return {lines["Kod"]: lines for lines in found}


@dataclass
class Ctx:
    server: Server
    tenant: UUID
    claude: Claude
    before: dict[str, Any] = field(default_factory=lambda: {})
    answer: dict[str, Any] = field(default_factory=lambda: {})
    failure: ToolFailed | None = None

    def show(self) -> dict[str, Any]:
        return self.claude.use("visa_bolagsuppgifter")

    def propose(self, *changes: dict[str, Any]) -> dict[str, Any]:
        return self.claude.change(
            "foresla_bolagsuppgifter", uppgifter=list(changes), anledning="Nytt bolag"
        )

    def approve(self, proposal: str) -> dict[str, Any]:
        return self.claude.change("godkann_bolagsuppgifter", forslag=proposal)

    def change(self, *changes: dict[str, Any]) -> dict[str, Any]:
        return self.approve(self.propose(*changes)["forslag"])

    def refused(self, *changes: dict[str, Any]) -> tuple[str, str]:
        """The code and message of why the facts are refused."""
        with pytest.raises(ToolFailed) as caught:
            self.change(*changes)
        self.failure = caught.value
        [error] = caught.value.problem["errors"]
        return error["code"], error["message"]


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        yield server


@pytest.fixture
def ctx(server: Server) -> Ctx:
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    return Ctx(server, tenant, Claude(server, tenant))


# --- Scenarios ---


@given("ett bolag utan företagsprofil")
@given("ett bolag som inte är kopplat till Fortnox")
def _(ctx: Ctx) -> None:
    assert ctx.show()["version"] == 0


@given("ett förslag på bolagets uppgifter")
def _(ctx: Ctx) -> None:
    ctx.before = ctx.show()
    ctx.propose(*facts())


@given("ett bolag med kvartalsmoms i företagsprofilen")
@given("att tenant A har en företagsprofil")
def _(ctx: Ctx) -> None:
    ctx.change(*facts())


@given("en läsare i bolaget")
def _(ctx: Ctx) -> None:
    ctx.change(*facts())
    ctx.server.role(ctx.tenant, AUDITOR, Role.READER)
    ctx.claude = Claude(ctx.server, ctx.tenant, AUDITOR)


@when("bolagets uppgifter visas")
@when("det inte har godkänts")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.show()


@when("alla obligatoriska uppgifter föreslås och godkänns")
def _(ctx: Ctx) -> None:
    ctx.change(*facts())


@when("alla obligatoriska uppgifter utom momsperioden föreslås och godkänns")
def _(ctx: Ctx) -> None:
    code, message = ctx.refused(*facts(without="momsperiod"))
    ctx.answer = {"code": code, "message": message}


@when(parsers.parse('månadsmoms från "{day}" föreslås och godkänns'))
def _(ctx: Ctx, day: str) -> None:
    assert day == MONTHLY_VAT["fran"]
    ctx.change(MONTHLY_VAT)


@when("läsaren föreslår en ändring")
def _(ctx: Ctx) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.propose(MONTHLY_VAT)
    ctx.failure = caught.value


@when("tenant B visar sina uppgifter")
def _(ctx: Ctx) -> None:
    other = ctx.server.db.new_tenant()
    ctx.server.role(other, EMIL, Role.MANAGER)
    ctx.answer = Claude(ctx.server, other).use("visa_bolagsuppgifter")


@then("finns en fråga för varje obligatorisk uppgift i mallen")
def _(ctx: Ctx) -> None:
    asked = {m["uppgift"]: (m["fraga"], m["obligatorisk"]) for m in ctx.answer["saknas"]}
    assert asked == {
        name: (template()[code]["Fråga"], template()[code]["Obligatoriskt"] == "ja")
        for name, code in NAMES.items()
    }


@then("inget värde är förvalt")
def _(ctx: Ctx) -> None:
    assert ctx.answer["uppgifter"] == {}


@then("har företagsprofilen en första version med dem")
def _(ctx: Ctx) -> None:
    answer = ctx.show()
    assert (answer["version"], answer["uppgifter"]) == (1, shown())
    assert {missing["uppgift"] for missing in answer["saknas"]} == OPTIONAL


@then("är företagsprofilen oförändrad")
def _(ctx: Ctx) -> None:
    assert ctx.answer == ctx.before


@then("underkänns det med momsperioden som saknad uppgift")
def _(ctx: Ctx) -> None:
    assert ctx.answer["code"] == "INCOMPLETE_PROFILE"
    assert "momsperiod" in ctx.answer["message"]
    assert ctx.show()["version"] == 0


@then(parsers.parse('gäller kvartalsmoms till och med "{day}" och månadsmoms därefter'))
def _(ctx: Ctx, day: str) -> None:
    assert day == "2027-06-30"  # the day before the first one of the new value
    assert ctx.show()["uppgifter"]["momsperiod"] == [
        {"fran": START, "varde": "kvartal"},
        {"fran": "2027-07-01", "varde": "månad"},
    ]


@then(parsers.parse('nekas det med felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None
    assert ctx.failure.problem["code"] == code
    answer = ctx.show()  # a reader can still see the facts
    assert answer["uppgifter"]["momsperiod"] == [{"fran": START, "varde": "kvartal"}]


@then("finns inget av tenant A:s värden i svaret")
def _(ctx: Ctx) -> None:
    assert (ctx.answer["version"], ctx.answer["uppgifter"]) == (0, {})
    assert "556000-0001" not in str(ctx.answer)


# --- What Claude needs to ask and to show ---


def test_a_question_comes_with_the_possible_answers(ctx: Ctx) -> None:
    missing = {m["uppgift"]: m for m in ctx.show()["saknas"]}
    assert {name: m["svar"] for name, m in missing.items() if m["svar"]} == {
        "bolagsform": ["aktiebolag", "enskild firma"],
        "bokforingsmetod": ["kontantmetoden", "faktureringsmetoden"],
        "momsperiod": ["månad", "kvartal", "år", "inte momsregistrerat"],
        "senarelaggning": ["ingen", "månad", "kvartal", "år"],
    }
    dated = {name for name, m in missing.items() if m["behover_startdatum"]}
    assert dated == {
        name for name, code in NAMES.items() if template()[code]["Ändras över tiden"] == "ja"
    }


def test_a_proposal_shows_what_would_change(ctx: Ctx) -> None:
    ctx.change(*facts())
    answer = ctx.propose(MONTHLY_VAT, {"uppgift": "bransch", "varde": "Konsult"})
    assert answer["bygger_pa_version"] == 1
    assert answer["andringar"] == [
        {"uppgift": "momsperiod", "gammalt": "kvartal", "nytt": "månad", "fran": "2027-07-01"},
        {"uppgift": "bransch", "gammalt": None, "nytt": "Konsult", "fran": None},
    ]


def test_an_approval_answers_with_the_facts_as_they_are_now(ctx: Ctx) -> None:
    answer = ctx.change(*facts(bransch="Konsult"))
    assert (answer["version"], answer["uppgifter"]) == (1, shown(bransch="Konsult"))


def test_an_optional_fact_can_be_removed(ctx: Ctx) -> None:
    ctx.change(*facts(om_bolaget="Hyr ut ett rum"))
    answer = ctx.change({"uppgift": "om_bolaget", "varde": None})
    assert "om_bolaget" not in answer["uppgifter"]


def test_every_answer_can_be_sent_back(ctx: Ctx) -> None:
    ctx.change(*facts())
    for name in ("bokforingsmetod", "momsperiod", "senarelaggning"):
        # Asked for in a company without a profile, where every question is left.
        other = ctx.server.db.new_tenant()
        ctx.server.role(other, EMIL, Role.MANAGER)
        missing = Claude(ctx.server, other).use("visa_bolagsuppgifter")["saknas"]
        [answers] = [m["svar"] for m in missing if m["uppgift"] == name]
        for value in answers:
            changed = ctx.change({"uppgift": name, "varde": value, "fran": "2028-01-01"})
            assert changed["uppgifter"][name][-1] == {"fran": "2028-01-01", "varde": value}


# --- What is refused ---


@pytest.mark.parametrize("name", [name for name in COMPLETE if name != "organisationsnummer"])
def test_a_missing_fact_is_never_assumed(ctx: Ctx, name: str) -> None:
    code, message = ctx.refused(*facts(without=name))
    assert code == "INCOMPLETE_PROFILE"
    assert name in message
    answer = ctx.show()
    assert answer["uppgifter"] == {}
    assert name in {missing["uppgift"] for missing in answer["saknas"]}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("momsperiod", "vecka"),
        ("momsperiod", "MONTH"),
        ("rakenskapsarets_sista_manad", 13),
        ("rakenskapsarets_sista_manad", True),
        ("nettoomsattning", 900000),
        ("nettoomsattning", "mycket"),
        ("arbetsgivare", "ja"),
        ("arbetsgivare", None),
    ],
)
def test_an_invalid_value_is_refused_by_the_name_of_the_fact(
    ctx: Ctx, name: str, value: object
) -> None:
    ctx.change(*facts())
    code, message = ctx.refused({"uppgift": name, "varde": value, "fran": "2027-01-01"})
    assert code == "INVALID_VALUE"
    assert name in message
    assert ctx.show()["version"] == 1


def test_a_start_date_is_asked_for(ctx: Ctx) -> None:
    ctx.change(*facts())
    code, message = ctx.refused({"uppgift": "momsperiod", "varde": "månad"})
    assert code == "INVALID_VALUE"
    assert "momsperiod" in message and "startdatum" in message


def test_a_sole_trader_must_have_the_calendar_year(ctx: Ctx) -> None:
    form: dict[str, Any] = {"bolagsform": "enskild firma", "rakenskapsarets_sista_manad": 6}
    code, message = ctx.refused(*facts(without="organisationsnummer", **form))
    assert code == "INVALID_VALUE"
    assert "BFL 3 kap. 1 §" in message


def test_an_outdated_proposal_is_refused(ctx: Ctx) -> None:
    ctx.change(*facts())
    old = ctx.propose(MONTHLY_VAT)["forslag"]
    ctx.change({"uppgift": "bransch", "varde": "Konsult"})
    with pytest.raises(ToolFailed) as caught:
        ctx.approve(old)
    assert [error["code"] for error in caught.value.problem["errors"]] == ["OUTDATED_PROPOSAL"]


def test_a_proposal_of_another_company_does_not_exist(ctx: Ctx) -> None:
    proposal = ctx.propose(*facts())["forslag"]
    other = ctx.server.db.new_tenant()
    ctx.server.role(other, EMIL, Role.MANAGER)
    for claude, missing in ((Claude(ctx.server, other), proposal), (ctx.claude, str(uuid4()))):
        with pytest.raises(ToolFailed) as caught:
            claude.change("godkann_bolagsuppgifter", forslag=missing)
        assert caught.value.problem["code"] == "NOT_FOUND"


def test_a_reader_cannot_approve(ctx: Ctx) -> None:
    proposal = ctx.propose(*facts())["forslag"]
    ctx.server.role(ctx.tenant, AUDITOR, Role.READER)
    with pytest.raises(ToolFailed) as caught:
        Claude(ctx.server, ctx.tenant, AUDITOR).change("godkann_bolagsuppgifter", forslag=proposal)
    assert caught.value.problem["code"] == "READ_ONLY"
    assert ctx.show()["version"] == 0


def test_a_personal_number_is_never_in_an_error(ctx: Ctx) -> None:
    """Neither with the first facts, whatever is wrong with it, nor when there are facts."""
    form: dict[str, Any] = {"bolagsform": "enskild firma"}
    for number in ("850101-12", PERSONAL_NUMBER, 8501011236):
        code, message = ctx.refused(*facts(**form, organisationsnummer=number))
        assert code == "NOT_VIA_CLAUDE" and "./admin nummer" in message
        assert "850101" not in str(ctx.failure)
    ctx.refused({"uppgift": "organisationsnummer", "varde": PERSONAL_NUMBER})
    assert "850101" not in str(ctx.failure)
    assert ctx.show()["version"] == 0
    ctx.change(*facts(without="organisationsnummer", **form))
    code, _ = ctx.refused({"uppgift": "organisationsnummer", "varde": PERSONAL_NUMBER})
    assert code == "NOT_VIA_CLAUDE"
    assert "850101" not in str(ctx.failure)


def test_a_personal_number_is_never_asked_for(ctx: Ctx) -> None:
    [asked] = [m for m in ctx.show()["saknas"] if m["uppgift"] == "organisationsnummer"]
    assert "personnummer" not in asked["fraga"]
    form: dict[str, Any] = {"bolagsform": "enskild firma"}
    ctx.change(*facts(without="organisationsnummer", **form))
    [missing] = [m for m in ctx.show()["saknas"] if m["uppgift"] == "organisationsnummer"]
    assert (missing["fraga"], missing["obligatorisk"]) == (None, False)
    assert "./admin nummer" in missing["laggs_in"]


def test_the_number_of_a_limited_company_can_be_added_later(ctx: Ctx) -> None:
    ctx.change(*facts(without="organisationsnummer"))
    [missing] = [m for m in ctx.show()["saknas"] if m["uppgift"] == "organisationsnummer"]
    assert missing["fraga"] == template()["organisation_number"]["Fråga"]
    answer = ctx.change({"uppgift": "organisationsnummer", "varde": "556000-0001"})
    assert (answer["version"], answer["uppgifter"]["organisationsnummer"]) == (2, "556000-0001")


def test_claude_is_told_to_wait_for_a_yes(ctx: Ctx) -> None:
    tools = {tool.name: tool for tool in ctx.claude.tools()}
    assert "sagt ja" in (tools["godkann_bolagsuppgifter"].description or "")
    assert "gissa aldrig" in (tools["foresla_bolagsuppgifter"].description or "").lower()
