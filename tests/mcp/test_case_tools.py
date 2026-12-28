"""Acceptance tests for the tools of the case bank, bound to specs/mcp/arenden.feature.

Everything goes through the MCP server, as when Claude uses it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from conftest import AUDITOR, EMIL, Claude, Database, Login, Server, ToolFailed, running
from mcp.types import Tool
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.api.access import Role

scenarios("mcp/arenden.feature")

HOTEL = "Kvittot för hotellet i Malmö saknas."
PASTED = f"Konto 2440 stämmer inte, 1 500 kr för mycket.\n{HOTEL}\nRing banken om A12."


@dataclass
class Ctx:
    server: Server
    tenant: UUID
    claude: Claude
    text_id: str = ""
    answer: dict[str, Any] = field(default_factory=lambda: {})
    before: list[dict[str, Any]] = field(default_factory=lambda: [])
    failure: ToolFailed | None = None
    tools: list[Tool] = field(default_factory=lambda: [])

    def paste(self, text: str) -> None:
        self.text_id = self.claude.change("lagg_in_text", text=text)["text_id"]

    def split(self, *cases: dict[str, Any]) -> dict[str, Any]:
        return self.claude.change("dela_upp", text_id=self.text_id, arenden=list(cases))

    def refused(self, *cases: dict[str, Any]) -> list[str]:
        """The codes of why the split is refused."""
        with pytest.raises(ToolFailed) as caught:
            self.split(*cases)
        self.failure = caught.value
        return [error["code"] for error in caught.value.problem["errors"]]

    def case(self, text: str = HOTEL, **fields: Any) -> int:
        """A new case about the whole of a new text."""
        self.paste(text)
        return self.split(draft(text, **fields))["arenden"][0]["nummer"]

    def show(self, number: int, **arguments: object) -> dict[str, Any]:
        return self.claude.use("visa_arende", nummer=number, **arguments)

    def edit(self, number: int, **changes: object) -> dict[str, Any]:
        return self.claude.change("uppdatera_arende", nummer=number, **changes)

    def found(self, **arguments: object) -> list[int]:
        return [hit["nummer"] for hit in self.claude.use("sok_arenden", **arguments)["traffar"]]


def draft(start: str, end: str | None = None, **fields: Any) -> dict[str, Any]:
    passage = {"fran": start} if end is None else {"fran": start, "till": end}
    return {"titel": "Ett ärende", "kallstycken": [passage], **fields}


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


@given("en inklistrad text i en session för tenant A")
def _(ctx: Ctx) -> None:
    ctx.paste(PASTED)


@given(parsers.parse('ett ärende med källstycket "{passage}"'))
def _(ctx: Ctx, passage: str) -> None:
    ctx.case("Lampan i förrådet är trasig.")
    ctx.paste(f"Att reda ut:\n{passage}")
    ctx.split(draft(passage, titel="Kvitto från resan"))


@given(parsers.parse('att ärende 7 fick anteckningen "{note}" i en tidigare session'))
def _(ctx: Ctx, note: str) -> None:
    ctx.paste(PASTED)
    ctx.split(*[draft(HOTEL)] * 7)
    ctx.edit(7, anteckning=note)


@given("ett öppet, ett väntande och ett stängt ärende")
def _(ctx: Ctx) -> None:
    ctx.paste(PASTED)
    ctx.split(*(draft(HOTEL, status=status) for status in ("öppet", "väntar", "klart")))


@given(parsers.parse('ett ärende som skapades med titeln "{title}"'))
def _(ctx: Ctx, title: str) -> None:
    ctx.case(titel=title)


@when(parsers.parse('titeln ändras till "{title}"'))
def _(ctx: Ctx, title: str) -> None:
    ctx.edit(1, andringar={"titel": title})


@then(parsers.parse('visar version 2 i historiken att titeln gick från "{old}" till "{new}"'))
def _(ctx: Ctx, old: str, new: str) -> None:
    first, second = ctx.show(1)["historik"]
    assert (first["version"], first["tidigare"]) == (1, {})
    assert (second["version"], second["tidigare"], second["andringar"]) == (
        2,
        {"titel": old},
        {"titel": new},
    )


@then("har varje version en tidpunkt och vem som gjorde den")
def _(ctx: Ctx) -> None:
    for event in ctx.show(1)["historik"]:
        assert datetime.fromisoformat(event["nar"]).tzinfo is not None
        assert event["vem"] == EMIL


@then(parsers.parse('har version 1 av ärendet titeln "{title}"'))
def _(ctx: Ctx, title: str) -> None:
    shown = ctx.show(1, version=1)
    assert (shown["titel"], shown["version"], shown["senaste_version"]) == (title, 1, 2)
    assert [event["version"] for event in shown["historik"]] == [1]
    assert shown["andrat"] == shown["historik"][0]["nar"]


@then(parsers.parse('har den senaste versionen titeln "{title}"'))
def _(ctx: Ctx, title: str) -> None:
    shown = ctx.show(1)
    assert (shown["titel"], shown["version"], shown["senaste_version"]) == (title, 2, 2)


@given("listan över MCP-verktyg")
def _(ctx: Ctx) -> None:
    ctx.tools = ctx.claude.tools()


@given("en inklistrad text som har delats upp i två ärenden")
def _(ctx: Ctx) -> None:
    ctx.paste(PASTED)
    ctx.split(draft(HOTEL, titel="Hotellet"), draft("Ring banken", titel="Banken"))


@given(parsers.parse('texten "{source}"'))
def _(ctx: Ctx, source: str) -> None:
    ctx.paste(source.replace("\\n", "\n"))


@given(parsers.parse('en inklistrad text med meningen "{sentence}"'))
def _(ctx: Ctx, sentence: str) -> None:
    ctx.case()
    ctx.case("Lampan är trasig.")
    ctx.before = [ctx.show(1), ctx.show(2)]
    ctx.answer = {"text": f"Hej!\n{sentence}\n{HOTEL}"}


@when("uppdelningen underkänns")
def _(ctx: Ctx) -> None:
    assert ctx.refused(draft(HOTEL), draft(HOTEL, belopp=["99"])) == ["NOT_IN_SOURCE"]


@when(parsers.parse('verktyget för sökning anropas med "{question}"'))
def _(ctx: Ctx, question: str) -> None:
    ctx.answer = ctx.claude.use("sok_arenden", fraga=question)


@when("ärende 7 visas i en ny session för samma bolag")
def _(ctx: Ctx) -> None:
    ctx.answer = Claude(ctx.server, ctx.tenant).use("visa_arende", nummer=7)


@when("verktyget för sökning anropas utan fråga")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.claude.use("sok_arenden")


@when("parametrarna granskas")
def _(ctx: Ctx) -> None:
    assert len(ctx.tools) >= 7


@when("Emil ändrar titeln på det ena ärendet")
def _(ctx: Ctx) -> None:
    ctx.edit(1, andringar={"titel": "Hotellet i Malmö"})


@when(parsers.parse('ett ärende skapas från "{start}" till "{end}"'))
def _(ctx: Ctx, start: str, end: str) -> None:
    ctx.answer = ctx.split(draft(start, end))


@when(parsers.parse('ett ärende skapas med citatet "{quote}"'))
def _(ctx: Ctx, quote: str) -> None:
    ctx.refused(draft(quote))


@when("det första kopplas till det andra")
def _(ctx: Ctx) -> None:
    ctx.claude.change("koppla_arenden", nummer=1, annat_nummer=2)


@when("texten sparas")
def _(ctx: Ctx) -> None:
    ctx.paste(ctx.answer["text"])


@then("finns texten kvar och kan delas upp igen")
def _(ctx: Ctx) -> None:
    assert ctx.found() == []
    assert ctx.split(draft(HOTEL))["arenden"][0]["kalltext"] == HOTEL


@then("innehåller svaret ärendets nummer, status och källstycke")
def _(ctx: Ctx) -> None:
    [hit] = ctx.answer["traffar"]
    assert (hit["nummer"], hit["titel"], hit["status"], hit["kalltext"]) == (
        2,
        "Kvitto från resan",
        "öppet",
        HOTEL,
    )


@then("syns anteckningen med tidpunkt och vem som skrev den")
def _(ctx: Ctx) -> None:
    created, note = ctx.answer["historik"]
    assert (created["handelse"], note["handelse"]) == ("skapat", "anteckning")
    assert (note["anteckning"], note["vem"]) == ("Frågat hotellet om en kopia", EMIL)
    assert datetime.fromisoformat(note["nar"]).tzinfo is not None


@then("visas det öppna och det väntande ärendet")
def _(ctx: Ctx) -> None:
    assert [hit["status"] for hit in ctx.answer["traffar"]] == ["väntar", "öppet"]


@given("12 öppna ärenden med sammanfattning och nästa steg")
def _(ctx: Ctx) -> None:
    ctx.paste(PASTED)
    fields = {"sammanfattning": "Kvittot är borta.", "nasta_steg": "Ring hotellet."}
    ctx.split(*[draft(HOTEL, titel=f"Kvitto {n}", **fields) for n in range(1, 13)])


@then("finns alla 12 med titel, status, sammanfattning och nästa steg")
def _(ctx: Ctx) -> None:
    hits = ctx.answer["traffar"]
    assert sorted(hit["titel"] for hit in hits) == sorted(f"Kvitto {n}" for n in range(1, 13))
    for hit in hits:
        assert (hit["status"], hit["typ"]) == ("öppet", "övrigt")
        assert (hit["sammanfattning"], hit["nasta_steg"]) == ("Kvittot är borta.", "Ring hotellet.")
    assert ctx.answer["antal"] == 12


@then("har inget av dem någon källtext")
def _(ctx: Ctx) -> None:
    assert not [hit for hit in ctx.answer["traffar"] if "kalltext" in hit]


@then("har inget verktyg en parameter för tenant")
def _(ctx: Ctx) -> None:
    names = [name for tool in ctx.tools for name in parameters(tool.input_schema)]
    assert not [name for name in names if "tenant" in name or "bolag" in name]


@then("visas den nya titeln")
def _(ctx: Ctx) -> None:
    assert ctx.show(1)["titel"] == "Hotellet i Malmö"


@then("finns den gamla titeln kvar i historiken")
def _(ctx: Ctx) -> None:
    created, changed = ctx.show(1)["historik"]
    assert created["andringar"]["titel"] == "Hotellet"
    assert (changed["handelse"], changed["andringar"]) == ("ändrat", {"titel": "Hotellet i Malmö"})


@then(parsers.parse('är ärendets källstycke "{passage}"'))
def _(ctx: Ctx, passage: str) -> None:
    assert [case["kalltext"] for case in ctx.answer["arenden"]] == [passage]


@then("redovisas de två andra meningarna som otäckta")
def _(ctx: Ctx) -> None:
    assert ctx.answer["otackt_kalltext"] == ["Konto 2440 är fel.", "Ring banken."]


@then(parsers.parse('underkänns det med felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None
    assert [error["code"] for error in ctx.failure.problem["errors"]] == [code]
    assert "ärende 1" in ctx.failure.problem["errors"][0]["message"]


@then("inget ärende är sparat")
def _(ctx: Ctx) -> None:
    assert ctx.found() == []


@then("visar båda ärendena kopplingen")
def _(ctx: Ctx) -> None:
    assert (ctx.show(1)["kopplade"], ctx.show(2)["kopplade"]) == ([2], [1])


@then("är alla befintliga ärenden oförändrade")
def _(ctx: Ctx) -> None:
    assert [ctx.show(1), ctx.show(2)] == ctx.before


# --- Rules from the spec without a scenario ---


def test_everything_about_a_case_can_be_read_back(ctx: Ctx) -> None:
    text = "Konto 2440 stämmer inte, 1 500,50 kr för mycket i A12."
    metadata: dict[str, Any] = {
        "sammanfattning": "Skulden är för stor",
        "status": "väntar",
        "typ": "oklar post",
        "rakenskapsar": 2025,
        "motpart": "Banken",
        "konton": ["2440"],
        "belopp": ["1 500,50"],
        "verifikationer": ["A12"],
        "taggar": ["bokslut"],
        "nasta_steg": "Ring banken",
    }
    ctx.text_id = ctx.claude.change("lagg_in_text", text=text, filnamn="lista.xlsx")["text_id"]
    ctx.split(draft(text, **metadata))
    shown = ctx.show(1)
    assert {name: shown[name] for name in metadata} == metadata
    assert (shown["filnamn"], shown["kalltext"]) == ("lista.xlsx", text)
    assert {**metadata, "titel": "Ett ärende"}.items() <= shown["historik"][0]["andringar"].items()


@pytest.mark.parametrize(
    ("source", "start", "end", "passage"),
    [
        ("Ett  kvitto\n saknas nu.", "Ett kvitto saknas", None, "Ett  kvitto\n saknas"),
        ("a b. c d. e", "a b", "b. c d.", "a b. c d."),
        ("Den 12 kom 1 500 kr. Ja", "1 500 kr", None, "1 500 kr"),
        ("Konto 2440: 500 kr, 7 st", "500 kr", None, "500 kr"),
        ("Belopp (12*3) + 5", "(12*3)", None, "(12*3)"),
        ("Kvittot saknas. Ett Kvitto finns", "Kvitto", None, "Kvitto"),
    ],
)
def test_a_quote_finds_its_passage(
    ctx: Ctx, source: str, start: str, end: str | None, passage: str
) -> None:
    ctx.paste(source)
    assert ctx.split(draft(start, end))["arenden"][0]["kalltext"] == passage


@pytest.mark.parametrize(
    ("source", "start", "end", "code"),
    [
        ("Först detta. Sedan detta.", "Sedan", "Först", "QUOTE_NOT_FOUND"),
        ("a b c", "a b c", "b", "QUOTE_NOT_FOUND"),
        ("Det kostar 1500 kr", "500 kr", None, "QUOTE_NOT_FOUND"),
        ("Det kostar 1 500 kr", "500 kr", None, "QUOTE_NOT_FOUND"),
        ("Det kostar 12,50 kr", "50 kr", None, "QUOTE_NOT_FOUND"),
        ("Det kostar 1 500 kr", "Det kostar 1", None, "QUOTE_NOT_FOUND"),
        ("Det kostar 12,50 kr", "Det kostar 12", None, "QUOTE_NOT_FOUND"),
        ("ja ja ja", "ja ja", None, "QUOTE_AMBIGUOUS"),
        ("Ett saknas. Två saknas.", "Ett", "saknas.", "QUOTE_AMBIGUOUS"),
    ],
)
def test_a_quote_that_does_not_point_out_a_passage(
    ctx: Ctx, source: str, start: str, end: str, code: str
) -> None:
    ctx.paste(source)
    assert ctx.refused(draft(start, end)) == [code]


def test_every_bad_quote_is_reported_at_once(ctx: Ctx) -> None:
    ctx.paste("Ett saknas. Två saknas.")
    codes = ctx.refused(draft("Tre"), draft("Ett"), draft("saknas"))
    assert codes == ["QUOTE_NOT_FOUND", "QUOTE_AMBIGUOUS"]


def test_a_text_or_case_of_another_company_does_not_exist(ctx: Ctx) -> None:
    number = ctx.case()
    other = ctx.server.db.new_tenant()
    ctx.server.role(other, EMIL, Role.MANAGER)
    elsewhere = Ctx(ctx.server, other, Claude(ctx.server, other), text_id=ctx.text_id)
    for attempt in (
        lambda: elsewhere.split(draft(HOTEL)),
        lambda: elsewhere.show(number),
        lambda: elsewhere.edit(number, anteckning="Hej"),
    ):
        with pytest.raises(ToolFailed) as caught:
            attempt()
        assert caught.value.problem["code"] == "NOT_FOUND"
    assert elsewhere.found() == []


def test_a_search_shows_ten_and_a_list_a_hundred_of_all_there_are(ctx: Ctx) -> None:
    ctx.paste(PASTED)
    ctx.split(*[draft(HOTEL)] * 101, draft(HOTEL, status="klart"))
    for arguments, shown, there_are in (
        ({"fraga": "hotellet"}, 10, 102),
        ({}, 100, 101),
        ({"filter": {"status": ["klart"]}}, 1, 1),
    ):
        answer = ctx.claude.use("sok_arenden", **arguments)
        assert (len(answer["traffar"]), answer["antal"]) == (shown, there_are)


def test_claude_is_told_to_show_a_short_table(ctx: Ctx) -> None:
    [search] = [tool for tool in ctx.claude.tools() if tool.name == "sok_arenden"]
    assert "| Nr | Ärende | Status | Nästa steg |" in (search.description or "")


def test_a_version_that_does_not_exist_is_not_found(ctx: Ctx) -> None:
    ctx.case()
    with pytest.raises(ToolFailed) as caught:
        ctx.show(1, version=2)
    assert caught.value.problem["code"] == "NOT_FOUND"


def test_claude_is_told_to_add_and_never_drop(ctx: Ctx) -> None:
    [edit] = [tool for tool in ctx.claude.tools() if tool.name == "uppdatera_arende"]
    assert "Ny information läggs till" in (edit.description or "")


def test_filters(ctx: Ctx) -> None:
    ctx.paste(PASTED)
    ctx.split(
        draft("Konto 2440", konton=["2440"], rakenskapsar=2025, taggar=["bokslut"]),
        draft(HOTEL, status="klart", motpart="Hotellet", typ="underlag saknas"),
    )
    for name, value in {"konto": "2440", "rakenskapsar": 2025, "tagg": "bokslut"}.items():
        assert ctx.found(filter={name: value}) == [1]
        assert ctx.found(filter={name: value, "status": ["klart"]}) == []
    for name, value in {"motpart": "hotellet", "typ": "underlag saknas"}.items():
        assert ctx.found(filter={name: value}) == []
        assert ctx.found(filter={name: value, "status": ["klart", "öppet"]}) == [2]
    assert ctx.found(fraga="hotellet") == [2]


def test_only_what_is_mentioned_changes(ctx: Ctx) -> None:
    ctx.case(motpart="Hotellet", rakenskapsar=2025, taggar=["resa"])
    before = ctx.show(1)
    after = ctx.edit(
        1,
        anteckning="Bokfört",
        andringar={"status": "klart", "verifikationer": ["L5"], "taggar": [], "rensa": ["motpart"]},
    )
    expected = {"status": "klart", "verifikationer": ["L5"], "taggar": [], "motpart": None}
    same = before.keys() - expected.keys() - {"historik", "andrat", "version", "senaste_version"}
    assert {name: after[name] for name in same} == {name: before[name] for name in same}
    assert {name: after[name] for name in expected} == expected
    assert [event["handelse"] for event in ctx.show(1)["historik"]] == [
        "skapat",
        "ändrat",
        "anteckning",
    ]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("lagg_in_text", {"text": " \n"}),
        ("lagg_in_text", {"text": "Hej", "filnamn": " "}),
        ("dela_upp", {"text_id": str(uuid4()), "arenden": []}),
        ("uppdatera_arende", {"nummer": 1}),
        ("uppdatera_arende", {"nummer": 1, "andringar": {}}),
        ("uppdatera_arende", {"nummer": 1, "anteckning": " "}),
        ("uppdatera_arende", {"nummer": 1, "andringar": {"titel": ""}}),
        ("uppdatera_arende", {"nummer": 1, "andringar": {"status": "stängt"}}),
        ("uppdatera_arende", {"nummer": 1, "andringar": {"belopp": [12.5]}}),
        ("uppdatera_arende", {"nummer": 1, "andringar": {"kalltext": "Annat"}}),
        ("koppla_arenden", {"nummer": 1, "annat_nummer": 1}),
        ("koppla_arenden", {"nummer": 1, "annat_nummer": 2}),
    ],
)
def test_what_makes_no_sense_is_refused_and_changes_nothing(
    ctx: Ctx, tool: str, arguments: dict[str, object]
) -> None:
    ctx.case()
    before = ctx.show(1)
    with pytest.raises(ToolFailed) as caught:
        ctx.claude.change(tool, **arguments)
    assert caught.value.problem.get("code") != "UNEXPECTED"
    assert ctx.show(1) == before


def test_a_reader_can_read_but_not_change(ctx: Ctx) -> None:
    ctx.case()
    ctx.server.role(ctx.tenant, AUDITOR, Role.READER)
    ctx.claude = Claude(ctx.server, ctx.tenant, AUDITOR)
    assert ctx.found() == [1]
    with pytest.raises(ToolFailed) as caught:
        ctx.edit(1, anteckning="Hej")
    assert caught.value.problem["code"] == "READ_ONLY"


def test_the_default_values_that_claude_sees_are_accepted(ctx: Ctx) -> None:
    [tool] = [tool for tool in ctx.claude.tools() if tool.name == "dela_upp"]
    fields = tool.input_schema["$defs"]["Draft"]["properties"]
    defaults = {name: value["default"] for name, value in fields.items() if "default" in value}
    shown = ctx.show(ctx.case(**defaults))
    assert {name: shown[name] for name in defaults} == defaults
    assert (defaults["status"], defaults["typ"]) == ("öppet", "övrigt")


def test_claude_accepts_the_names_of_the_parameters(ctx: Ctx) -> None:
    """The Claude API refuses tools with å, ä or ö in the name of a parameter."""
    for tool in ctx.claude.tools():
        for name in [tool.name, *parameters(tool.input_schema)]:
            assert re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name)
