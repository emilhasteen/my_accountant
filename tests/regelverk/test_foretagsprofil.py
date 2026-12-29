"""Tests for regelverk/foretagsprofil.md, bound to specs/regelverk/foretagsprofil.feature.

Format of the template (at most 200 lines). Text before the first field and under ``#`` or
``##`` headings is free. A field is a heading followed by exactly these lines, in this
order, each on one line (no wrapping, no other text; blank lines are ignored)::

    ### Momsperiod
    Kod: vat_period
    Typ: kod (MONTH, QUARTER, YEAR, NONE)
    Gäller: AB, EF
    Obligatoriskt: ja
    Ändras över tiden: ja
    Styr: R-FRIST-01, R-FRIST-03, momsdeklarationen
    Fråga: Hur ofta redovisar bolaget moms?

* The fields are the ones in FIELDS below: those headings, in that order (the spec table).
* Typ: codes ``kod (A, B)`` in the order of the spec; yes/no ``ja/nej``; a number
  ``tal (low–high)`` with an en dash; an amount ``belopp (kr)``; text ``text``. What the
  spec says about EF is part of the type of year_end_month and organisation_number.
* Gäller is ``AB, EF`` for all fields. Obligatoriskt and Ändras över tiden are ``ja``/``nej``.
* Styr is a list separated by ", ". An item is one rule id (R-FRIST-NN or R-BFL-NN) or
  plain words for something else, without commas and without "R-".
* Fråga is what Claude asks Emil and ends with "?".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from pytest_bdd import given, scenarios, then, when

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "regelverk" / "foretagsprofil.md"
RULE_FILES = (ROOT / "regelverk" / "frister.md", ROOT / "regelverk" / "bokforingslagen.md")

LABELS = ("Kod", "Typ", "Gäller", "Obligatoriskt", "Ändras över tiden", "Styr", "Fråga")
RULE_ID = re.compile(r"R-(?:FRIST|BFL)-\d{2}")

# name -> (code, type, mandatory, changes over time), from the table in the spec
FIELDS: dict[str, tuple[str, str, str, str]] = {
    "Bolagsform": ("company_form", "kod (AB, EF)", "ja", "nej"),
    "Organisationsnummer": ("organisation_number", "text (för EF ett personnummer)", "nej", "nej"),
    "Räkenskapsårets sista månad": ("year_end_month", "tal (1–12), för EF alltid 12", "ja", "ja"),
    "Bokföringsmetod": ("accounting_method", "kod (CASH, ACCRUAL)", "ja", "ja"),
    "Momsperiod": ("vat_period", "kod (MONTH, QUARTER, YEAR, NONE)", "ja", "ja"),
    "Senareläggning av bokföringen": (
        "booking_deferral",
        "kod (NONE, MONTH, QUARTER, YEAR)",
        "ja",
        "ja",
    ),
    "Normal nettoomsättning per år": ("normal_turnover", "belopp (kr)", "ja", "ja"),
    "Arbetsgivare": ("is_employer", "ja/nej", "ja", "ja"),
    "Preliminärskatt": ("has_preliminary_tax", "ja/nej", "ja", "ja"),
    "Handel inom EU": ("eu_trade", "ja/nej", "ja", "ja"),
    "Momsunderlag över 40 mnkr": ("large_taxpayer", "ja/nej", "ja", "ja"),
    "Bransch": ("industry", "text", "nej", "nej"),
    "Om bolaget": ("notes", "text", "nej", "nej"),
}


def frist(*numbers: int) -> set[str]:
    return {f"R-FRIST-{n:02d}" for n in numbers}


# code -> rules of which the field must point to at least one
GOVERNS: dict[str, set[str]] = {
    "vat_period": frist(1, 2, 3, 4, 5, 6),
    "eu_trade": frist(4, 5, 6),
    "large_taxpayer": frist(1, 2, 3, 7, 8, 9),
    "is_employer": frist(7, 8),
    "has_preliminary_tax": frist(9),
    "booking_deferral": {"R-BFL-02"},
    "accounting_method": {"R-BFL-03"},
}

scenarios("regelverk/foretagsprofil.feature")


@dataclass
class Field:
    name: str
    lines: dict[str, str] = field(default_factory=lambda: {})

    @property
    def code(self) -> str:
        return self.lines["Kod"]

    @property
    def governs(self) -> list[str]:
        return self.lines["Styr"].split(", ")


def parse_template(text: str) -> list[Field]:
    """Read the field sections and reject every line in them that is not understood."""
    fields: list[Field] = []
    current: Field | None = None

    def close() -> None:
        if current and len(current.lines) != len(LABELS):
            raise ValueError(f"{current.name}: raden {LABELS[len(current.lines)]} saknas")

    for line in text.splitlines():
        if line.startswith("#"):
            close()
            current = None
            heading = re.fullmatch(r"### (\S(?:.*\S)?)", line)
            if heading:
                current = Field(heading[1])
                fields.append(current)
            elif line.startswith("###"):
                raise ValueError(f"okänd rubrik: {line!r}")
        elif not line.strip():
            continue
        elif current is None:
            if line.startswith(tuple(f"{label}:" for label in LABELS)):
                raise ValueError(f"rad utanför ett fält: {line!r}")
        else:
            add_line(current, line)
    close()
    return fields


def add_line(target: Field, line: str) -> None:
    if len(target.lines) == len(LABELS):
        raise ValueError(f"{target.name}: en rad för mycket: {line!r}")
    label = LABELS[len(target.lines)]
    match = re.fullmatch(rf"{label}: (\S(?:.*\S)?)", line)
    if not match:
        raise ValueError(f"{target.name}: väntade raden {label}, fick {line!r}")
    value: str = match[1]
    if label in ("Obligatoriskt", "Ändras över tiden") and value not in ("ja", "nej"):
        raise ValueError(f"{target.name}: {label} är ja eller nej: {line!r}")
    if label == "Gäller" and value not in ("AB", "EF", "AB, EF"):
        raise ValueError(f"{target.name}: okänd bolagsform: {line!r}")
    if label == "Styr":
        for item in value.split(", "):
            bad_reference = "R-" in item and not RULE_ID.fullmatch(item)
            if bad_reference or "," in item or not item.strip():
                raise ValueError(f"{target.name}: kan inte läsa {item!r} i Styr")
    target.lines[label] = value


def read_template() -> str:
    assert TEMPLATE.exists(), "regelverk/foretagsprofil.md saknas"
    return TEMPLATE.read_text(encoding="utf-8")


def load_fields() -> dict[str, Field]:
    fields = parse_template(read_template())
    codes = [f.code for f in fields]
    assert len(codes) == len(set(codes)), f"koder står två gånger: {codes}"
    return {f.code: f for f in fields}


def known_rules() -> set[str]:
    text = "\n".join(path.read_text(encoding="utf-8") for path in RULE_FILES)
    return set(re.findall(rf"^### ({RULE_ID.pattern}):", text, re.MULTILINE))


def has_check_digit(number: str) -> bool:
    """The Luhn check over the ten digits of an organisation or personal identity number."""
    digits = [int(c) for c in number if c.isdigit()][-10:]
    products = (d * (2 if i % 2 == 0 else 1) for i, d in enumerate(digits))
    return sum(p // 10 + p % 10 for p in products) % 10 == 0


def identity_numbers(text: str) -> list[str]:
    candidates = re.findall(r"(?<!\d)(?:\d{2})?\d{6}[-+– ]?\d{4}(?!\d)", text)
    return [c for c in candidates if has_check_digit(c)]


# --- Scenarios ---


@dataclass
class Ctx:
    text: str = ""
    fields: dict[str, Field] = field(default_factory=lambda: {})


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given('mallen i "regelverk/foretagsprofil.md"')
def _(ctx: Ctx) -> None:
    ctx.text = read_template()
    ctx.fields = load_fields()


@when("fälten läses")
def _(ctx: Ctx) -> None:
    assert ctx.fields


@then("har varje fält kod, typ, vem det gäller, om det är obligatoriskt och en fråga")
def _(ctx: Ctx) -> None:
    for entry in ctx.fields.values():
        for label in ("Kod", "Typ", "Gäller", "Obligatoriskt", "Fråga"):
            assert entry.lines.get(label), f"{entry.name}: {label}"


@then("finns varje regel som ett fält pekar på i regelverket")
def _(ctx: Ctx) -> None:
    rules = known_rules()
    for entry in ctx.fields.values():
        for item in entry.governs:
            if RULE_ID.fullmatch(item):
                assert item in rules, f"{entry.name}: {item} finns inte"


@then(
    "är bolagsform, räkenskapsårets sista månad, momsperiod, arbetsgivare, preliminärskatt, "
    "handel inom EU och momsunderlag över 40 mnkr obligatoriska för AB och EF"
)
def _(ctx: Ctx) -> None:
    for code in (
        "company_form",
        "year_end_month",
        "vat_period",
        "is_employer",
        "has_preliminary_tax",
        "eu_trade",
        "large_taxpayer",
    ):
        lines = ctx.fields[code].lines
        assert (lines["Obligatoriskt"], lines["Gäller"]) == ("ja", "AB, EF"), code


@then("ändras momsperiod, bokföringsmetod och senareläggning över tiden")
def _(ctx: Ctx) -> None:
    for code in ("vat_period", "accounting_method", "booking_deferral"):
        assert ctx.fields[code].lines["Ändras över tiden"] == "ja", code


@then("ändras inte bolagsform")
def _(ctx: Ctx) -> None:
    assert ctx.fields["company_form"].lines["Ändras över tiden"] == "nej"


@then("finns inget organisationsnummer eller personnummer i den")
def _(ctx: Ctx) -> None:
    assert identity_numbers(ctx.text) == []


# --- The template as a whole ---


def test_the_fields_are_those_of_the_spec_in_order() -> None:
    assert [f.name for f in parse_template(read_template())] == list(FIELDS)


@pytest.mark.parametrize("name", FIELDS)
def test_field_matches_the_spec(name: str) -> None:
    code, kind, mandatory, changes = FIELDS[name]
    entry = load_fields().get(code)
    assert entry is not None, f"{code} saknas"
    assert entry.name == name
    assert {label: entry.lines[label] for label in LABELS[1:5]} == {
        "Typ": kind,
        "Gäller": "AB, EF",
        "Obligatoriskt": mandatory,
        "Ändras över tiden": changes,
    }


def test_every_question_ends_with_a_question_mark() -> None:
    for entry in load_fields().values():
        assert entry.lines["Fråga"].endswith("?"), entry.name


@pytest.mark.parametrize("code", GOVERNS)
def test_field_points_to_a_rule_it_governs(code: str) -> None:
    assert GOVERNS[code] & set(load_fields()[code].governs), f"{code}: {sorted(GOVERNS[code])}"


def test_template_is_at_most_200_lines() -> None:
    assert len(read_template().splitlines()) <= 200


# --- The helpers ---


def test_the_expected_rules_exist() -> None:
    assert set[str]().union(*GOVERNS.values()) <= known_rules()


# 811218-9876 is the made-up example number of the Swedish Tax Agency.
@pytest.mark.parametrize(
    "number", ["811218-9876", "8112189876", "19811218-9876", "198112189876", "811218 9876"]
)
def test_identity_number_is_found(number: str) -> None:
    assert identity_numbers(f"Kod {number}.") == [number]


@pytest.mark.parametrize("text", ["811218-9875", "SFS 2024:342", "3000000 kr", "81121898760000"])
def test_other_digits_are_not_an_identity_number(text: str) -> None:
    assert identity_numbers(text) == []


VALID = """# Mall

Fri text.

### Momsperiod
Kod: vat_period
Typ: kod (MONTH, QUARTER, YEAR, NONE)
Gäller: AB, EF
Obligatoriskt: ja
Ändras över tiden: ja
Styr: R-FRIST-01, momsdeklarationen
Fråga: Hur ofta redovisar bolaget moms?
"""


def test_parser_reads_a_field() -> None:
    (entry,) = parse_template(VALID)
    assert (entry.name, entry.code, entry.governs) == (
        "Momsperiod",
        "vat_period",
        ["R-FRIST-01", "momsdeklarationen"],
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("### Momsperiod", "###Momsperiod"),
        ("### Momsperiod", "#### Momsperiod"),
        ("### Momsperiod", "## Momsperiod"),
        ("Kod: vat_period", "Kod:vat_period"),
        ("Typ:", "Type:"),
        ("Gäller: AB, EF", "Gäller: AB och EF"),
        ("Obligatoriskt: ja", "Obligatoriskt: Ja"),
        ("Ändras över tiden: ja", "Ändras över tiden: ibland"),
        ("Obligatoriskt: ja\nÄndras över tiden: ja", "Ändras över tiden: ja\nObligatoriskt: ja"),
        ("R-FRIST-01", "R-FRIST-1"),
        ("R-FRIST-01", "R-MOMS-01"),
        ("R-FRIST-01", "R-FRIST-01 och R-FRIST-03"),
        ("momsdeklarationen", "momsdeklarationen,"),
        ("moms?", "moms?\nmer text"),
        ("\nFråga: Hur ofta redovisar bolaget moms?", ""),
    ],
)
def test_parser_rejects_a_misspelled_line(old: str, new: str) -> None:
    assert old in VALID
    with pytest.raises(ValueError):
        parse_template(VALID.replace(old, new))
