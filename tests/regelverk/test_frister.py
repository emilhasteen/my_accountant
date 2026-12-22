"""Tests for the deadline rules in regelverk/frister.md, bound to specs/regelverk/frister.feature.

The expected dates are the tables in the statutes, written out by hand. They are
compared with what the parameters in the rule file give, so a wrong parameter fails.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

ROOT = Path(__file__).resolve().parents[2]
RULE_FILE = ROOT / "regelverk" / "frister.md"
FEATURE_FILE = ROOT / "specs" / "regelverk" / "frister.feature"
HOLIDAY_RULE = "helgregel"
UNITS = {"månader", "dag i månaden", "månad-dag", "månad i beskattningsåret"}
SOURCE = re.compile(r"\b(SFL|ABL|ÅRL|BFL) \d+ kap\. \d+( [a-z])?( och \d+)? §§?")
MONTHS: list[str] = [
    "januari",
    "februari",
    "mars",
    "april",
    "maj",
    "juni",
    "juli",
    "augusti",
    "september",
    "oktober",
    "november",
    "december",
]

scenarios("regelverk/frister.feature")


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

    def number(self, name: str) -> int:
        return int(self.parameters[name].value)


def parse_rules(text: str) -> list[Rule]:
    """Read ``### R-FRIST-NN: name`` sections.

    Fields are ``Key: value`` lines. Parameters are ``- name = value (unit)`` lines.
    """
    rules: list[Rule] = []
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("#"):
            current = None
            heading = re.fullmatch(r"### (R-FRIST-\d{2}): (.+)", line)
            if heading:
                rules.append(Rule(heading[1], heading[2]))
            elif line.startswith("###"):
                raise ValueError(f"okänd rubrik: {line}")
            continue
        if not rules or not line.strip():
            current = None
            continue
        rule = rules[-1]
        pair = re.fullmatch(r"(Källa|Gäller|Regel|Parametrar):\s*(.*)", line)
        if pair:
            key: str = pair[1]
            assert key not in rule.fields, f"{rule.id}: {key} står två gånger"
            rule.fields[key] = pair[2]
            current = key
        elif current == "Parametrar":
            item = re.fullmatch(r"- (\w+) = (\S+) \((.+)\)", line)
            assert item, f"{rule.id}: kan inte läsa parametern {line!r}"
            assert item[1] not in rule.parameters, f"{rule.id}: {item[1]} står två gånger"
            rule.parameters[item[1]] = Parameter(item[2], item[3])
        elif current:
            rule.fields[current] += " " + line.strip()
    return rules


def load_rules() -> list[Rule]:
    assert RULE_FILE.exists(), "regelverk/frister.md saknas"
    return parse_rules(RULE_FILE.read_text(encoding="utf-8"))


def deadlines(rules: list[Rule]) -> list[Rule]:
    return [r for r in rules if r.name.lower() != HOLIDAY_RULE]


def find(rules: list[Rule], name: str, applies: str) -> Rule:
    hits = [r for r in rules if (r.name.lower(), r.fields.get("Gäller")) == (name.lower(), applies)]
    assert len(hits) == 1, f"{name} / {applies}: {len(hits)} regler"
    return hits[0]


def month_day(rule: Rule, name: str) -> tuple[int, int]:
    parameter = rule.parameters[name]
    assert parameter.unit == "månad-dag"
    month, day = parameter.value.split("-")
    return int(month), int(day)


def swedish_date(text: str) -> tuple[int, int]:
    day, month = text.split()
    return MONTHS.index(month) + 1, int(day)


def due(rule: Rule, period_end: int, prefix: str = "") -> tuple[int, int]:
    """Month and day when the period that ends in month ``period_end`` is due."""
    month = (period_end + rule.number("månader_efter") - 1) % 12 + 1
    special = f"{prefix}dag_{MONTHS[month - 1]}"
    return month, rule.number(special if special in rule.parameters else f"{prefix}dag")


# --- Scenarios ---


@dataclass
class Ctx:
    rules: list[Rule] = field(default_factory=lambda: [])
    rule: Rule | None = None
    year_end: str = ""


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given('regelfilen "regelverk/frister.md"')
def _(ctx: Ctx) -> None:
    ctx.rules = load_rules()


@when("fristerna läses")
def _(ctx: Ctx) -> None:
    assert deadlines(ctx.rules)


@then("har varje frist en källa, ett villkor för när den gäller och minst en parameter")
def _(ctx: Ctx) -> None:
    for rule in deadlines(ctx.rules):
        assert SOURCE.search(rule.fields.get("Källa", "")), rule.id
        assert rule.fields.get("Gäller"), rule.id
        assert rule.fields.get("Regel"), rule.id
        assert rule.parameters, rule.id


@when(parsers.parse('fristen för "{name}" med villkoret "{applies}" läses'))
def _(ctx: Ctx, name: str, applies: str) -> None:
    ctx.rule = find(ctx.rules, name, applies)


@then(parsers.parse('är källan "{source}"'))
def _(ctx: Ctx, source: str) -> None:
    assert ctx.rule is not None
    assert ctx.rule.fields["Källa"] == source


@when(parsers.parse('fristerna för ett beskattningsår som går ut "{year_end}" läses'))
def _(ctx: Ctx, year_end: str) -> None:
    ctx.year_end = "slut_" + year_end.replace(" ", "_")


@then(
    parsers.parse('är sista dagen för helårsmoms "{vat}" och för inkomstdeklaration "{income_tax}"')
)
def _(ctx: Ctx, vat: str, income_tax: str) -> None:
    vat_rule = find(ctx.rules, "moms, helår", "AB utan EU-handel")
    tax_rule = find(ctx.rules, "inkomstdeklaration 2", "AB")
    assert month_day(vat_rule, ctx.year_end) == swedish_date(vat)
    assert month_day(tax_rule, ctx.year_end) == swedish_date(income_tax)


@when("helgregeln läses")
def _(ctx: Ctx) -> None:
    ctx.rule = next((r for r in ctx.rules if r.name.lower() == HOLIDAY_RULE), None)


@then(
    "omfattar den lördag, söndag, allmän helgdag, midsommarafton, julafton och nyårsafton",
)
def _(ctx: Ctx) -> None:
    assert ctx.rule is not None
    assert "1930:173" in ctx.rule.fields["Källa"]
    text = ctx.rule.fields["Regel"]
    for day in ("lördag", "söndag", "helgdag", "midsommarafton", "julafton", "nyårsafton"):
        assert day in text, day
    assert "nästa vardag" in text


# --- Invariants ---


def test_rule_ids_are_unique_and_consecutive() -> None:
    ids = [r.id for r in load_rules()]
    assert ids == [f"R-FRIST-{n:02d}" for n in range(1, len(ids) + 1)]


def test_every_deadline_has_a_row_in_the_feature_with_the_same_source() -> None:
    text = FEATURE_FILE.read_text(encoding="utf-8")
    rows = [
        tuple(cell.strip() for cell in line.strip().strip("|").split("|"))
        for line in text.splitlines()
        if "§" in line and line.strip().startswith("|")
    ]
    rules = [
        (r.name.lower(), r.fields.get("Gäller"), r.fields.get("Källa"))
        for r in deadlines(load_rules())
    ]
    assert Counter(rules) == Counter(rows)


def test_parameters_have_known_units_and_valid_values() -> None:
    for rule in load_rules():
        for name, parameter in rule.parameters.items():
            where = f"{rule.id} {name}"
            assert parameter.unit in UNITS, where
            if parameter.unit == "månad-dag":
                month, day = month_day(rule, name)
                assert 1 <= month <= 12 and 1 <= day <= 31, where
            elif parameter.unit == "dag i månaden":
                assert 1 <= int(parameter.value) <= 31, where
            else:
                assert 1 <= int(parameter.value) <= 12, where


# Period end month -> month and day, from the tables in the statutes.
STATUTORY_TABLES: list[tuple[str, str, str, dict[int, tuple[int, int]]]] = [
    # SFL 26 kap. 26 and 27 §§: the column for punktskattedeklaration
    (
        "moms, månad",
        "ej större",
        "",
        {
            1: (3, 12),
            2: (4, 12),
            3: (5, 12),
            4: (6, 12),
            5: (7, 12),
            6: (8, 17),
            7: (9, 12),
            8: (10, 12),
            9: (11, 12),
            10: (12, 12),
            11: (1, 17),
            12: (2, 12),
        },
    ),
    # SFL 26 kap. 30 §
    (
        "moms, månad",
        "större",
        "",
        {m: (m % 12 + 1, 27 if m == 11 else 26) for m in range(1, 13)},
    ),
    # SFL 26 kap. 26 §
    ("moms, kvartal", "ej större", "", {3: (5, 12), 6: (8, 17), 9: (11, 12), 12: (2, 12)}),
    # SFL 26 kap. 33 §
    (
        "moms, helår",
        "med EU-handel",
        "",
        {12: (2, 26), 4: (6, 26), 6: (8, 26), 8: (10, 26), 10: (12, 27)},
    ),
    # SFL 26 kap. 26 and 32 §§
    (
        "arbetsgivardeklaration",
        "ej större",
        "",
        {m: (m % 12 + 1, 17 if m in (7, 12) else 12) for m in range(1, 13)},
    ),
    # SFL 26 kap. 30 §
    (
        "arbetsgivardeklaration",
        "större",
        "",
        {m: (m % 12 + 1, 27 if m == 11 else 26) for m in range(1, 13)},
    ),
    # SFL 62 kap. 3 §: large companies pay before they file
    (
        "arbetsgivardeklaration",
        "större",
        "betalning_",
        {m: (m % 12 + 1, 17 if m == 12 else 12) for m in range(1, 13)},
    ),
]


@pytest.mark.parametrize(("name", "applies", "prefix", "table"), STATUTORY_TABLES)
def test_periodic_deadlines_match_the_statutory_table(
    name: str, applies: str, prefix: str, table: dict[int, tuple[int, int]]
) -> None:
    rule = find(load_rules(), name, applies)
    assert {end: due(rule, end, prefix) for end in table} == table


# SFL 62 kap. 4 §
def test_preliminary_tax_days_and_payment_months() -> None:
    rule = find(load_rules(), "debiterad preliminärskatt", "F-skatt eller särskild A-skatt")
    days = {m: rule.number(f"dag_{m}") for m in ("januari", "augusti", "augusti_större")}
    assert rule.number("dag") == 12
    assert days == {"januari": 17, "augusti": 17, "augusti_större": 12}
    assert rule.parameters["första_månad"] == Parameter("2", "månad i beskattningsåret")
    assert rule.number("månader_efter_årets_slut") == 1


@pytest.mark.parametrize(
    ("name", "applies", "expected"),
    [
        ("moms, helår", "EF utan EU-handel", (5, 12)),  # SFL 26 kap. 33 a §
        ("inkomstdeklaration 1", "EF", (5, 2)),  # SFL 32 kap. 1 §
    ],
)
def test_fixed_dates(name: str, applies: str, expected: tuple[int, int]) -> None:
    assert month_day(find(load_rules(), name, applies), "senast") == expected


@pytest.mark.parametrize(
    ("name", "applies", "expected"),
    [
        ("årsstämma", "AB", {"månader_efter": 6}),  # ABL 7 kap. 10 §
        ("årsbokslut", "EF", {"månader_efter": 6}),  # BFL 6 kap. 7 §
        # ÅRL 8 kap. 3 and 6 §§
        ("årsredovisning", "AB", {"månader_efter_fastställelse": 1, "månader_efter": 7}),
    ],
)
def test_deadlines_in_months(name: str, applies: str, expected: dict[str, int]) -> None:
    rule = find(load_rules(), name, applies)
    assert {key: rule.number(key) for key in rule.parameters} == expected
    assert {p.unit for p in rule.parameters.values()} == {"månader"}
