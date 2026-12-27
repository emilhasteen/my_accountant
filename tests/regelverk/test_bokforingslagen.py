"""Tests for regelverk/bokforingslagen.md, bound to specs/regelverk/bokforingslagen.feature.

The expected values are BFL and BFNAR 2013:2, written out by hand.

Format of the rule file (at most 200 lines). Text before the first rule and under
``##`` headings is free. A rule is::

    ### R-BFL-01: Short name

    Källa: BFL 5 kap. 2 §, BFNAR 2013:2 p. 3.1–3.3
    Gäller: AB och enskild firma, båda bokföringsmetoderna
    Regel: Text that may wrap onto the following lines.
    Parametrar:
    - name = value (unit)
    Att verifiera: optional.

* Numbers run R-BFL-01, R-BFL-02, ... without gaps. Every rule has Källa, Gäller and Regel.
* A blank line ends a field, so a Regel is one paragraph. A wrapped line must not start
  with a single word followed by a colon. ``Parametrar:`` stands alone on its line.
* Källa matching: every scenario except the first has a source comment on the line above
  it. There is exactly one rule per such comment, and its Källa line is that comment
  verbatim (en dash in ranges), optionally followed by ", " and further citations of the
  form ``BFL 5 kap. 9 §`` or ``p. 3.15`` (with or without ``BFNAR 2013:2``). Rules are
  found by that source, so their names are free. There are no rules without a scenario.

Parameters, as ``name = value (unit)``. Values are digits only (3000000, not 3 000 000).
Rules not listed here have no parameters.

BFNAR 2013:2 p. 3.6–3.8 (deferred bookkeeping):
    månadsfrist = 50 (dagar)                            after the month, no condition
    kvartalsfrist = 50 (dagar)                          after the quarter
    kvartalsfrist_högst_nettoomsättning = 3000000 (kr)
    årsfrist = 60 (dagar)                               after the financial year
    årsfrist_högst_nettoomsättning = 1000000 (kr)
    årsfrist_högst_verifikationer = 50 (verifikationer)
    årsfrist_högst_affärshändelser = 250 (affärshändelser)
BFL 5 kap. 2 § tredje stycket (cash method):
    högst_nettoomsättning = 3000000 (kr)
BFL 7 kap. 2 § (archiving):
    bevarandetid = 7 (år)
BFL 6 kap. 1 och 3 §§ (closing the books):
    förenklat_årsbokslut_högst_nettoomsättning = 3000000 (kr)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

ROOT = Path(__file__).resolve().parents[2]
RULE_FILE = ROOT / "regelverk" / "bokforingslagen.md"
FEATURE_FILE = ROOT / "specs" / "regelverk" / "bokforingslagen.feature"

CASH_TIMING = "BFL 5 kap. 2 §, BFNAR 2013:2 p. 3.1–3.3"
DEFERRAL = "BFNAR 2013:2 p. 3.6–3.8"
CORRECTION = "BFL 5 kap. 5 §"
CASH_METHOD = "BFL 5 kap. 2 § tredje stycket"
ARCHIVING = "BFL 7 kap. 2 §"
VOUCHER = "BFL 5 kap. 7 §"
HISTORY = "BFL 5 kap. 11 §"
CLOSING = "BFL 6 kap. 1 och 3 §§"

# The wording after "Givet regeln om" -> the source comment of that scenario.
TOPICS = {
    "när kontanta in- och utbetalningar ska bokföras": CASH_TIMING,
    "senareläggning av bokföringen": DEFERRAL,
    "rättelse av bokföringsposter": CORRECTION,
    "när kontantmetoden får användas": CASH_METHOD,
    "arkivering": ARCHIVING,
    "vad en verifikation ska innehålla": VOUCHER,
    "systemdokumentation och behandlingshistorik": HISTORY,
    "hur den löpande bokföringen avslutas": CLOSING,
}

EXPECTED_PARAMETERS: dict[str, dict[str, tuple[str, str]]] = {
    CASH_TIMING: {},
    # BFNAR 2013:2 p. 3.6, 3.7 and 3.8
    DEFERRAL: {
        "månadsfrist": ("50", "dagar"),
        "kvartalsfrist": ("50", "dagar"),
        "kvartalsfrist_högst_nettoomsättning": ("3000000", "kr"),
        "årsfrist": ("60", "dagar"),
        "årsfrist_högst_nettoomsättning": ("1000000", "kr"),
        "årsfrist_högst_verifikationer": ("50", "verifikationer"),
        "årsfrist_högst_affärshändelser": ("250", "affärshändelser"),
    },
    CORRECTION: {},
    CASH_METHOD: {"högst_nettoomsättning": ("3000000", "kr")},
    ARCHIVING: {"bevarandetid": ("7", "år")},
    VOUCHER: {},
    HISTORY: {},
    # BFL 6 kap. 3 §
    CLOSING: {"förenklat_årsbokslut_högst_nettoomsättning": ("3000000", "kr")},
}

# Every provision in the checklist of the spec.
REQUIRED_PROVISIONS = {
    *(f"BFL {p}" for p in ("5:2", "5:5", "5:7", "5:11", "6:1", "6:3", "7:2")),
    *(f"p. 3.{n}" for n in (1, 2, 3, 6, 7, 8)),
}

LAW = r"BFL \d+ kap\. \d+(?: och \d+)? §§?(?: (?:första|andra|tredje|fjärde) stycket)?"
POINTS = r"(?:BFNAR 2013:2 )?p\. \d+\.\d+(?:–\d+\.\d+)?"
CITATION = re.compile(f"{LAW}|{POINTS}")

scenarios("regelverk/bokforingslagen.feature")


@dataclass(frozen=True)
class Parameter:
    value: str
    unit: str


@dataclass
class Rule:
    id: str
    name: str
    fields: dict[str, str] = field(default_factory=lambda: {})
    parameters: dict[str, Parameter] = field(default_factory=lambda: {})

    @property
    def source(self) -> str:
        return self.fields.get("Källa", "")

    @property
    def text(self) -> str:
        return self.fields.get("Regel", "")


def parse_rules(text: str) -> list[Rule]:
    """Read the rule sections and reject every line in them that is not understood."""
    rules: list[Rule] = []
    rule: Rule | None = None
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("#"):
            rule, current = None, None
            heading = re.fullmatch(r"### (R-BFL-\d{2}): (\S.*)", line)
            if heading:
                rule = Rule(heading[1], heading[2])
                rules.append(rule)
            elif line.startswith("###") or "R-BFL" in line:
                raise ValueError(f"okänd rubrik: {line!r}")
            continue
        if not line.strip():
            current = None
            continue
        pair = re.fullmatch(r"(Källa|Gäller|Regel|Parametrar|Att verifiera):(?: (.*))?", line)
        if rule is None:
            if pair and pair[1] != "Att verifiera":
                raise ValueError(f"fält utanför en regel: {line!r}")
            continue
        if pair:
            key: str = pair[1]
            value: str = (pair[2] or "").strip()
            if key in rule.fields:
                raise ValueError(f"{rule.id}: {key} står två gånger")
            if key == "Parametrar" and value:
                raise ValueError(f"{rule.id}: parametrarna står på egna rader: {line!r}")
            rule.fields[key] = value
            current = key
        elif current == "Parametrar":
            item = re.fullmatch(r"- (\w+) = (\d+) \(([^()]+)\)", line)
            if not item:
                raise ValueError(f"{rule.id}: kan inte läsa parametern {line!r}")
            if item[1] in rule.parameters:
                raise ValueError(f"{rule.id}: {item[1]} står två gånger")
            rule.parameters[item[1]] = Parameter(item[2], item[3])
        elif current and not re.match(r"\s*(\w+:|[-*] \w+ =)", line):
            rule.fields[current] = f"{rule.fields[current]} {line.strip()}".strip()
        else:
            raise ValueError(f"{rule.id}: kan inte läsa raden {line!r}")
    return rules


def load_rules() -> list[Rule]:
    assert RULE_FILE.exists(), "regelverk/bokforingslagen.md saknas"
    return parse_rules(RULE_FILE.read_text(encoding="utf-8"))


def scenario_sources() -> list[str]:
    """The source comment on the line above each scenario."""
    lines = [line.strip() for line in FEATURE_FILE.read_text(encoding="utf-8").splitlines()]
    return [
        above.removeprefix("#").strip()
        for above, line in pairwise(lines)
        if line.startswith("Scenario") and above.startswith("#")
    ]


def cites(rule: Rule, source: str) -> bool:
    return rule.source == source or rule.source.startswith(f"{source}, ")


def find(rules: list[Rule], source: str) -> Rule:
    hits = [r for r in rules if cites(r, source)]
    assert len(hits) == 1, f"{source}: {len(hits)} regler"
    return hits[0]


def provisions(source: str) -> set[str]:
    """Single paragraphs and BFNAR points named by a source line."""
    found: set[str] = set()
    for chapter, first, second in re.findall(r"BFL (\d+) kap\. (\d+)(?: och (\d+))? §", source):
        found |= {f"BFL {chapter}:{p}" for p in (first, second) if p}
    for chapter, first, last in re.findall(r"p\. (\d+)\.(\d+)(?:–\d+\.(\d+))?", source):
        found |= {f"p. {chapter}.{n}" for n in range(int(first), int(last or first) + 1)}
    return found


def has(rule: Rule, *words: str) -> None:
    text = rule.text.lower()
    for word in words:
        assert word.lower() in text, f"{rule.id}: {word!r} saknas i regeln"


def has_parameter(rule: Rule, source: str, name: str) -> None:
    expected = Parameter(*EXPECTED_PARAMETERS[source][name])
    assert rule.parameters.get(name) == expected, f"{rule.id}: {name}"


# --- Scenarios ---


@dataclass
class Ctx:
    rules: list[Rule] = field(default_factory=lambda: [])
    found: Rule | None = None

    @property
    def rule(self) -> Rule:
        assert self.found is not None
        return self.found


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given('regelfilen "regelverk/bokforingslagen.md"')
def _(ctx: Ctx) -> None:
    ctx.rules = load_rules()


@when("reglerna läses")
def _(ctx: Ctx) -> None:
    assert ctx.rules


@then('har varje regel en rad "Källa:" med lag och paragraf')
def _(ctx: Ctx) -> None:
    for rule in ctx.rules:
        assert re.search(f"{LAW}|BFNAR 2013:2", rule.source), rule.id


@then("citerar minst ett scenario i den här filen samma källa")
def _(ctx: Ctx) -> None:
    sources = scenario_sources()
    for rule in ctx.rules:
        assert any(cites(rule, s) for s in sources), f"{rule.id}: {rule.source}"


@given(parsers.re(r"regeln om (?P<topic>.+)"))
def _(ctx: Ctx, topic: str) -> None:
    ctx.found = find(load_rules(), TOPICS[topic])


@then(parsers.parse('anger den "{words}" och källan "{source}"'))
def _(ctx: Ctx, words: str, source: str) -> None:
    has(ctx.rule, words)
    assert source in ctx.rule.source


@then("finns parametrarna 50 dagar efter månad, 50 dagar efter kvartal och 60 dagar efter år")
def _(ctx: Ctx) -> None:
    for name in ("månadsfrist", "kvartalsfrist", "årsfrist"):
        has_parameter(ctx.rule, DEFERRAL, name)


@then('anger var och en sitt villkor och källan "BFNAR 2013:2"')
def _(ctx: Ctx) -> None:
    for name in EXPECTED_PARAMETERS[DEFERRAL]:
        has_parameter(ctx.rule, DEFERRAL, name)
    has(ctx.rule, "månad", "kvartal", "räkenskapsår")
    assert "BFNAR 2013:2" in ctx.rule.source


@then('anger den att det ursprungliga ska framgå och källan "BFL 5 kap. 5 §"')
def _(ctx: Ctx) -> None:
    has(ctx.rule, "ursprungliga", "framgå")
    assert "BFL 5 kap. 5 §" in ctx.rule.source


@then("finns parametern nettoomsättning normalt högst 3 000 000 kr")
def _(ctx: Ctx) -> None:
    has_parameter(ctx.rule, CASH_METHOD, "högst_nettoomsättning")
    has(ctx.rule, "normalt")


@then("anger den att obetalda fordringar och skulder bokförs vid räkenskapsårets slut")
def _(ctx: Ctx) -> None:
    has(ctx.rule, "obetalda", "fordringar", "skulder", "räkenskapsårets")
    assert re.search(r"räkenskapsårets (slut|utgång)", ctx.rule.text), ctx.rule.id


@then(parsers.parse('anger den "{words}"'))
def _(ctx: Ctx, words: str) -> None:
    has(ctx.rule, words)


@then(
    "anger den när verifikationen sammanställdes, när affärshändelsen inträffade, "
    "vad den avser, beloppet, motparten och ett verifikationsnummer"
)
def _(ctx: Ctx) -> None:
    has(ctx.rule, "sammanställ", "inträffa", "avser", "belopp", "motpart", "verifikationsnummer")


@then("anger den årsredovisning för AB och årsbokslut för EF")
def _(ctx: Ctx) -> None:
    has(ctx.rule, "årsredovisning", "årsbokslut")
    assert re.search(r"\bAB\b|[Aa]ktiebolag", ctx.rule.text), ctx.rule.id
    assert re.search(r"\bEF\b|[Ee]nskild", ctx.rule.text), ctx.rule.id


@then("finns parametern nettoomsättning normalt högst 3 000 000 kr för förenklat årsbokslut")
def _(ctx: Ctx) -> None:
    has_parameter(ctx.rule, CLOSING, "förenklat_årsbokslut_högst_nettoomsättning")
    has(ctx.rule, "normalt", "förenklat")


# --- The rule file as a whole ---


def test_rule_ids_are_unique_and_consecutive() -> None:
    ids = [r.id for r in load_rules()]
    assert ids == [f"R-BFL-{n:02d}" for n in range(1, len(ids) + 1)]


def test_every_rule_has_source_scope_and_text() -> None:
    for rule in load_rules():
        for key in ("Källa", "Gäller", "Regel"):
            assert rule.fields.get(key), f"{rule.id}: {key}"
        for citation in rule.source.split(", "):
            assert CITATION.fullmatch(citation), f"{rule.id}: {citation!r}"


def test_there_is_one_rule_per_scenario_source() -> None:
    sources = scenario_sources()
    assert sorted(sources) == sorted(TOPICS.values())
    rules = load_rules()
    assert {find(rules, s).id for s in sources} == {r.id for r in rules}
    assert len(rules) == len(sources)


@pytest.mark.parametrize("source", EXPECTED_PARAMETERS)
def test_parameters_match_the_statutes(source: str) -> None:
    rule = find(load_rules(), source)
    expected = {name: Parameter(*p) for name, p in EXPECTED_PARAMETERS[source].items()}
    assert rule.parameters == expected


def test_all_provisions_in_the_spec_are_cited() -> None:
    cited = {p for rule in load_rules() for p in provisions(rule.source)}
    assert REQUIRED_PROVISIONS - cited == set()


# BFNAR 2013:2 p. 3.6–3.8, second paragraphs, and p. 3.15
def test_deferral_names_its_exception_and_the_cash_method_start() -> None:
    rule = find(load_rules(), DEFERRAL)
    has(rule, "registreringsordning", "kontant", "betalning")
    assert "3.15" in rule.source + rule.text


# BFNAR 2013:2 p. 2.17 and 2.18: the way of the app is required, not a choice.
def test_correction_separates_the_law_from_the_app() -> None:
    rule = find(load_rules(), CORRECTION)
    has(rule, "datorbaserad", "rättelsepost", "appen", "ny verifikation")
    assert {"p. 2.17", "p. 2.18"} <= provisions(rule.source)


def test_rule_file_is_at_most_200_lines() -> None:
    assert RULE_FILE.exists(), "regelverk/bokforingslagen.md saknas"
    assert len(RULE_FILE.read_text(encoding="utf-8").splitlines()) <= 200


# --- The parser ---

VALID = """### R-BFL-01: Namn

Källa: BFL 7 kap. 2 §
Gäller: AB
Regel: Text som
fortsätter.
Parametrar:
- bevarandetid = 7 (år)
"""


def test_parser_reads_a_rule() -> None:
    (rule,) = parse_rules(VALID)
    assert (rule.id, rule.source, rule.text) == (
        "R-BFL-01",
        "BFL 7 kap. 2 §",
        "Text som fortsätter.",
    )
    assert rule.parameters == {"bevarandetid": Parameter("7", "år")}


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("### R-BFL-01: Namn", "### R-BFL-1: Namn"),
        ("### R-BFL-01: Namn", "## R-BFL-01: Namn"),
        ("Gäller: AB", "Galler: AB"),
        ("Gäller: AB", "Gäller: AB\nGäller: EF"),
        ("fortsätter.", "fortsätter.\n\nLös text."),
        ("Parametrar:", "Parametar:"),
        ("Parametrar:", "Parametrar: inga"),
        ("- bevarandetid = 7 (år)", "- bevarandetid: 7 (år)"),
        ("- bevarandetid = 7 (år)", "- bevarandetid = sju (år)"),
        ("- bevarandetid = 7 (år)", "- bevarandetid = 7"),
        ("- bevarandetid = 7 (år)", "- bevarandetid = 7 (år)\n\n- annan = 1 (år)"),
    ],
)
def test_parser_rejects_a_misspelled_line(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        parse_rules(VALID.replace(old, new))
