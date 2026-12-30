"""Acceptance tests for a new company with its facts, bound to
specs/mcp/nytt-bolag-med-uppgifter.feature.

Everything goes through "Alla bolag". The shape of the answers, where the spec is silent, is
fixed here:

* ``uppgifter`` is a list of ``uppgift`` and ``varde``, with the names and values of
  ``foresla_bolagsuppgifter`` but no day of their own. ``varde`` null skips an optional one.
* ``prova_nytt_bolag(namn, fran?, uppgifter?)`` answers ``bolag``, ``uppgifter`` (``uppgift``,
  ``varde``, ``fran``, ``kommer_fran`` and, for what follows from something else, ``skal``),
  ``fragor`` (as ``saknas`` in ``visa_bolagsuppgifter``), ``fel`` (``uppgift`` and ``fel``)
  and ``senare``, a list of texts. A missing ``fran`` is a question too.
* ``skapa_bolag`` never fills in a value that Claude has not sent, since Emil may not have seen
  it. With facts it also answers ``uppgifter`` (as in ``visa_bolagsuppgifter``), ``frister``
  (the five nearest rows from today, as in the calendar) and ``forsenade``, how many rows are
  already overdue.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import pytest
from conftest import ToolFailed
from pytest_bdd import given, parsers, scenarios, then, when
from test_new_company import Ctx, ctx, server

from my_accountant.mcp import calendar_tools

__all__ = ["ctx", "server"]  # Fixtures.

scenarios("mcp/nytt-bolag-med-uppgifter.feature")

START = "2027-01-01"
PERSONAL_NUMBER = "850101-1236"
FACTS: dict[str, object] = {
    "bolagsform": "aktiebolag",
    "rakenskapsarets_sista_manad": 12,
    "bokforingsmetod": "faktureringsmetoden",
    "momsperiod": "kvartal",
    "senarelaggning": "månad",
    "nettoomsattning": "900 000,00",
    "arbetsgivare": False,
    "preliminarskatt": True,
    "eu_handel": False,
    "over_40_mnkr": False,
}
OPTIONAL = {"organisationsnummer", "bransch", "om_bolaget"}
SOLE_TRADER: dict[str, object] = {"bolagsform": "enskild firma"}


def sent(facts: dict[str, object]) -> list[dict[str, object]]:
    return [{"uppgift": name, "varde": value} for name, value in facts.items()]


def without(name: str) -> dict[str, object]:
    return {fact: value for fact, value in FACTS.items() if fact != name}


@dataclass
class New:
    """What happens with a new company."""

    ctx: Ctx
    name: str = "Exempel AB"
    facts: dict[str, object] = field(default_factory=lambda: FACTS)
    answer: dict[str, Any] = field(default_factory=lambda: {})
    before: dict[str, Any] = field(default_factory=lambda: {})
    companies: int = 0

    def try_out(self, facts: dict[str, object], start: str | None = START) -> dict[str, Any]:
        day = {"fran": start} if start else {}
        self.answer = self.ctx.all.use(
            "prova_nytt_bolag", namn=self.name, uppgifter=sent(facts), **day
        )
        return self.answer

    def create(self, call_id: str = "a-1", **changes: Any) -> dict[str, Any]:
        arguments = {"namn": self.name, "fran": START, "uppgifter": sent(self.facts)} | changes
        self.ctx.failure = None
        try:
            answer = self.ctx.all.use("skapa_bolag", anrop_id=call_id, **arguments)
        except ToolFailed as failure:
            self.ctx.failure = failure
            return {}
        self.ctx.answers.append(answer)
        return answer

    def shown(self) -> dict[str, dict[str, Any]]:
        return {row["uppgift"]: row for row in self.answer["uppgifter"]}

    def questions(self) -> dict[str, dict[str, Any]]:
        return {question["uppgift"]: question for question in self.answer["fragor"]}

    def errors(self) -> dict[str, str]:
        return {error["uppgift"]: error["fel"] for error in self.answer["fel"]}

    def nothing_created(self) -> bool:
        return (
            self.ctx.roles() == self.ctx.before
            and self.ctx.companies() == self.companies
            and self.ctx.auth0.requests == []
        )

    def saved(self) -> dict[str, Any]:
        """The facts, as the company's own connection shows them."""
        return self.ctx.own_connection().use("visa_bolagsuppgifter")


@pytest.fixture
def new(ctx: Ctx) -> Iterator[New]:
    at = datetime.fromisoformat("2027-05-10T21:30:00+00:00")
    overrides = ctx.server.app.dependency_overrides
    overrides[calendar_tools.now] = lambda: at
    yield New(ctx, companies=ctx.companies())
    del overrides[calendar_tools.now]


# --- Scenarios ---


@given("att Emil får skapa bolag")
def _(new: New) -> None:
    assert new.ctx.emil in new.ctx.settings.creators


@given(parsers.parse('alla obligatoriska uppgifter för den enskilda firman "{name}"'))
def _(new: New, name: str) -> None:
    new.name, new.facts = name, FACTS | SOLE_TRADER
    assert new.try_out(new.facts)["fel"] == []
    assert not any(question["obligatorisk"] for question in new.answer["fragor"])


@given("tenant A med uppgifter, där Emil är ansvarig")
def _(new: New) -> None:
    new.create()
    new.before = new.saved()
    new.companies, new.ctx.before = new.ctx.companies(), new.ctx.roles()
    new.ctx.auth0.requests.clear()


@when("Emil skapar bolaget med uppgifterna")
def _(new: New) -> None:
    new.answer = new.create()


@when(parsers.parse('"{name}" provas med bara bolagsformen "{form}"'))
@when(parsers.parse('"{name}" provas med bolagsformen "{form}"'))
def _(new: New, name: str, form: str) -> None:
    new.name = name
    new.try_out({"bolagsform": form})


@when(parsers.parse('"{name}" provas med nettoomsättningen "{turnover}"'))
def _(new: New, name: str, turnover: str) -> None:
    new.name = name
    new.try_out({"bolagsform": "aktiebolag", "nettoomsattning": turnover})


@when(parsers.parse('bolaget "{name}" skapas utan momsperiod men med övriga uppgifter'))
def _(new: New, name: str) -> None:
    new.name, new.facts = name, without("momsperiod")
    new.create()


@when("samma anrop om att skapa bolaget med uppgifter skickas två gånger")
def _(new: New) -> None:
    assert new.create() == new.create() != {}


@when("Emil skapar ett bolag med samma namn och andra uppgifter")
def _(new: New) -> None:
    new.facts = FACTS | {"momsperiod": "år"}
    new.create("a-2")


@then(parsers.parse('visar "Alla bolag" fristerna för "{name}"'))
def _(new: New, name: str) -> None:
    calendars = new.ctx.all.use("visa_alla_kalendrar")
    assert calendars["utan_kalender"] == []
    assert {row["bolag"] for row in calendars["rader"]} == {name}
    assert "moms" in {row["aktivitet"] for row in calendars["rader"]}


@then("svaret visar de närmaste fristerna och vad som är kvar att göra")
def _(new: New) -> None:
    coming = [
        row
        for row in new.ctx.all.use("visa_alla_kalendrar", till="2028-12-31")["rader"]
        if row["status"] == "kommande"
    ]
    keys = ("aktivitet", "period", "sista_dag")
    assert len(coming) > 5
    assert [[row[k] for k in keys] for row in new.answer["frister"]] == [
        [row[k] for k in keys] for row in coming[:5]
    ]
    assert new.ctx.auth0.lets_claude_in(new.answer["adress"])
    steps = " ".join(new.answer["nasta_steg"])
    assert "Connectors" in steps and "bokföring" in steps and "ärenden" in steps
    assert "./admin nummer" in steps
    assert "frågorna" not in steps  # They have been answered.


@then("finns en fråga för varje obligatorisk uppgift som saknas")
def _(new: New) -> None:
    mandatory = {name for name, question in new.questions().items() if question["obligatorisk"]}
    assert mandatory == FACTS.keys() - {"bolagsform"}
    assert new.questions()["momsperiod"]["svar"] == [
        "månad",
        "kvartal",
        "år",
        "inte momsregistrerat",
    ]
    assert all(question["fraga"] for question in new.answer["fragor"])


@then("inget bolag är skapat")
def _(new: New) -> None:
    assert new.nothing_created()


@then(parsers.parse('är räkenskapsårets sista månad {month:d}, med skälet "{source}"'))
def _(new: New, month: int, source: str) -> None:
    row = new.shown()["rakenskapsarets_sista_manad"]
    assert (row["varde"], row["fran"], row["kommer_fran"]) == (month, START, "följer av")
    assert source in row["skal"]
    assert "rakenskapsarets_sista_manad" not in new.questions()


@then("är svaret om momsunderlag över 40 miljoner nej, med skälet angivet")
def _(new: New) -> None:
    row = new.shown()["over_40_mnkr"]
    assert (row["varde"], row["kommer_fran"]) == (False, "följer av")
    assert "nettoomsättning" in row["skal"]
    assert "over_40_mnkr" not in new.questions()


@then("finns frågan om momsunderlag över 40 miljoner kvar")
def _(new: New) -> None:
    assert "over_40_mnkr" in new.questions()
    assert "over_40_mnkr" not in new.shown()


@then("skapas inget och svaret säger att momsperioden saknas")
def _(new: New) -> None:
    assert new.ctx.failure is not None
    [error] = new.ctx.failure.problem["errors"]
    assert error["code"] == "INCOMPLETE_PROFILE" and "momsperiod" in error["message"]
    assert new.nothing_created()


@then("finns ingen fråga om organisationsnummer")
def _(new: New) -> None:
    assert "organisationsnummer" not in new.questions()


@then("svaret säger att numret läggs in på servern")
def _(new: New) -> None:
    assert any("./admin nummer" in later for later in new.answer["senare"])


@then("finns ett enda bolag och dess uppgifter har version 1")
def _(new: New) -> None:
    assert len(new.ctx.roles()) == 1
    assert len(new.ctx.auth0.apis) == 1
    assert new.saved()["version"] == 1


@then("skapas inget och tenant A:s uppgifter är oförändrade")
def _(new: New) -> None:
    assert new.ctx.code == "COMPANY_EXISTS"
    assert new.nothing_created()
    assert new.saved() == new.before


# --- Trying ---


def test_an_empty_try_asks_for_everything_but_the_number(new: New) -> None:
    """The number waits for the form, so that no one answers with a personal number."""
    new.answer = new.ctx.all.use("prova_nytt_bolag", namn="Exempel AB")
    assert new.questions().keys() == {"fran"} | FACTS.keys() | OPTIONAL - {"organisationsnummer"}
    assert new.questions()["fran"]["obligatorisk"] is True
    assert new.answer["uppgifter"] == [] and new.answer["fel"] == []


def test_an_answer_is_shown_as_it_will_be_saved(new: New) -> None:
    new.facts = FACTS | {"organisationsnummer": "556000-0001", "bransch": "Bygg"}
    shown = new.try_out(new.facts)["uppgifter"]
    assert new.questions().keys() == {"om_bolaget"}
    assert {row["uppgift"]: row["varde"] for row in shown} == new.facts
    assert {row["kommer_fran"] for row in shown} == {"svar"}
    assert "fran" not in new.shown()["bransch"]
    created = new.create(uppgifter=sent({row["uppgift"]: row["varde"] for row in shown}))
    expected = {
        row["uppgift"]: [{"fran": row["fran"], "varde": row["varde"]}]
        if "fran" in row
        else row["varde"]
        for row in shown
    }
    assert created["uppgifter"] == new.saved()["uppgifter"] == expected


def test_an_optional_question_can_be_skipped(new: New) -> None:
    skipped: dict[str, object] = {name: None for name in OPTIONAL}
    answer = new.try_out(FACTS | skipped)
    assert (answer["fragor"], answer["fel"]) == ([], [])
    assert not OPTIONAL & new.shown().keys()
    new.facts = FACTS | skipped
    assert not OPTIONAL & new.create()["uppgifter"].keys()


def test_every_error_comes_at_once_and_its_question_stays(new: New) -> None:
    wrong: dict[str, object] = {
        "bolagsform": "aktiebolag",
        "momsperiod": "vecka",
        "nettoomsattning": 900000,
        "rakenskapsarets_sista_manad": 13,
        "arbetsgivare": None,
    }
    new.try_out(wrong)
    assert new.errors().keys() == wrong.keys() - {"bolagsform"}
    assert "kvartal" in new.errors()["momsperiod"]
    assert new.errors().keys() <= new.questions().keys()
    assert new.shown().keys() == {"bolagsform"}


def test_a_fact_with_two_values_is_an_error(new: New) -> None:
    twice = [*sent({"momsperiod": "kvartal"}), *sent({"momsperiod": "år"})]
    new.answer = new.ctx.all.use("prova_nytt_bolag", namn="Exempel AB", uppgifter=twice)
    assert new.errors().keys() == {"momsperiod"}


def test_a_sole_trader_with_another_year_is_an_error(new: New) -> None:
    new.try_out(SOLE_TRADER | {"rakenskapsarets_sista_manad": 6})
    assert "BFL 3 kap. 1 §" in new.errors()["rakenskapsarets_sista_manad"]
    new.facts = FACTS | SOLE_TRADER | {"rakenskapsarets_sista_manad": 6}
    new.create()
    assert "BFL 3 kap. 1 §" in str(new.ctx.failure)
    assert new.nothing_created()


@pytest.mark.parametrize(
    ("turnover", "follows"),
    [("0,00", True), ("20 000 000,00", True), ("20 000 000,01", False), ("40 000 000,00", False)],
)
def test_only_a_turnover_far_below_the_limit_answers_the_question(
    new: New, turnover: str, follows: bool
) -> None:
    new.try_out({"nettoomsattning": turnover})
    assert ("over_40_mnkr" in new.shown()) is follows
    assert ("over_40_mnkr" in new.questions()) is not follows


def test_an_answer_goes_before_what_would_follow(new: New) -> None:
    new.try_out({"nettoomsattning": "900 000,00", "over_40_mnkr": True})
    row = new.shown()["over_40_mnkr"]
    assert (row["varde"], row["kommer_fran"]) == (True, "svar")


@pytest.mark.parametrize(
    ("start", "changes", "fact"),
    [
        ("2031-01-01", {}, "fran"),  # The calendar reaches three years ahead.
        ("2206-01-01", {}, "fran"),
        (START, {"over_40_mnkr": True}, "momsperiod"),  # It needs VAT every month.
    ],
)
def test_facts_that_the_calendar_cannot_use_are_found_before_anything_is_created(
    new: New, start: str, changes: dict[str, object], fact: str
) -> None:
    new.facts = FACTS | changes
    new.try_out(new.facts, start)
    assert new.errors().keys() == {fact}
    assert fact in new.questions()
    assert new.nothing_created()
    new.create(fran=start)
    assert new.ctx.failure is not None
    assert [fact in e["message"] for e in new.ctx.failure.problem["errors"]] == [True]
    assert new.nothing_created()


def test_a_name_that_is_taken_is_found_before_the_questions(new: New) -> None:
    new.create()
    with pytest.raises(ToolFailed) as caught:
        new.try_out(FACTS)
    assert caught.value.problem["code"] == "COMPANY_EXISTS"


def test_only_someone_who_may_create_can_try(new: New) -> None:
    new.ctx.configure(creators=frozenset())
    with pytest.raises(ToolFailed) as caught:
        new.try_out(FACTS)
    assert caught.value.problem["code"] == "NOT_ALLOWED"


# --- Creating ---


@pytest.mark.parametrize("name", list(FACTS))
def test_a_missing_fact_is_never_filled_in(new: New, name: str) -> None:
    """Not even one that follows from another: Emil has not seen it."""
    new.facts = FACTS | SOLE_TRADER
    new.facts = {fact: value for fact, value in new.facts.items() if fact != name}
    new.create()
    assert new.ctx.failure is not None
    assert [name in error["message"] for error in new.ctx.failure.problem["errors"]] == [True]
    assert new.nothing_created()


def test_facts_need_a_first_day(new: New) -> None:
    new.create(fran=None)
    assert "fran" in str(new.ctx.failure)
    new.create(uppgifter=None)
    assert "INCOMPLETE_PROFILE" in str(new.ctx.failure)
    assert new.nothing_created()


def test_a_call_id_is_good_for_one_set_of_facts(new: New) -> None:
    new.create()
    first = new.saved()
    new.facts = FACTS | {"momsperiod": "år"}
    new.create()
    assert new.ctx.code == "IDEMPOTENCY_KEY_REUSED"
    new.create(fran="2027-02-01")
    assert new.ctx.code == "IDEMPOTENCY_KEY_REUSED"
    new.ctx.create(new.name)  # Without facts.
    assert new.ctx.code == "IDEMPOTENCY_KEY_REUSED"
    assert new.saved() == first


def test_an_empty_company_does_not_get_facts_from_the_same_call(new: New) -> None:
    new.ctx.create(new.name)
    new.create()
    assert new.ctx.code == "IDEMPOTENCY_KEY_REUSED"
    assert new.saved()["version"] == 0


def test_the_same_call_at_the_same_time_gives_one_version(new: New) -> None:
    arguments = {"namn": new.name, "fran": START, "uppgifter": sent(FACTS), "anrop_id": "a-1"}
    with ThreadPoolExecutor(4) as pool:
        calls = [pool.submit(new.ctx.all.use, "skapa_bolag", **arguments) for _ in range(4)]
        answers = [call.result() for call in calls]
    assert all(answer == answers[0] for answer in answers)
    new.ctx.answers.append(answers[0])
    assert (len(new.ctx.roles()), new.saved()["version"]) == (1, 1)


def test_nothing_is_left_when_the_login_service_is_down(new: New) -> None:
    new.ctx.auth0.down = True
    new.create()
    assert new.ctx.code == "LOGIN_UNAVAILABLE"
    assert new.ctx.companies() == new.companies
    new.ctx.auth0.down = False
    new.create()
    assert new.saved()["version"] == 1


def test_what_is_overdue_is_counted_but_not_listed(new: New) -> None:
    """The facts can start long ago, and every deadline since then is unmarked."""
    answer = new.create(fran="2026-01-01")
    overdue = [
        row
        for row in new.ctx.all.use("visa_alla_kalendrar")["rader"]
        if row["status"] == "försenad"
    ]
    assert answer["forsenade"] == len(overdue) > 0
    assert all(row["sista_dag"] >= "2027-05-10" for row in answer["frister"])


# --- Personal numbers ---


def test_a_personal_number_is_refused_and_never_repeated(
    new: New, caplog: pytest.LogCaptureFixture
) -> None:
    number: dict[str, object] = {"organisationsnummer": PERSONAL_NUMBER}
    for form in (SOLE_TRADER, {}):  # Before the form is known, it could be either.
        new.try_out(form | number)
        assert "./admin nummer" in new.errors()["organisationsnummer"]
        assert "850101" not in str(new.answer)
    new.facts = FACTS | SOLE_TRADER | number
    new.create()
    assert new.ctx.failure is not None
    assert [e["code"] for e in new.ctx.failure.problem["errors"]] == ["NOT_VIA_CLAUDE"]
    assert "850101" not in str(new.ctx.failure) + caplog.text
    assert new.nothing_created()


# --- What Claude is told ---


def test_claude_is_told_how_to_ask(new: New) -> None:
    tools = {tool.name: tool for tool in new.ctx.all.tools()}
    trying, creating = tools["prova_nytt_bolag"], tools["skapa_bolag"]
    assert trying.annotations is not None and trying.annotations.read_only_hint is True
    description = (trying.description or "").lower()
    for words in ("numrerat", "ett meddelande", "gissa aldrig", "personnummer"):
        assert words in description
    assert "sagt ja" in (creating.description or "")
    assert "prova_nytt_bolag" in new.ctx.all.instructions()


def test_the_facts_of_another_company_are_out_of_reach(new: New) -> None:
    """No tool of "Alla bolag" shows them or takes a company."""
    new.create()
    for tool in new.ctx.all.tools():
        assert not {"tenant", "tenant_id", "bolag"} & set(tool.input_schema["properties"])
    assert "momsperiod" not in str(new.ctx.all.use("visa_alla_kalendrar"))
