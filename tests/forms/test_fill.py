"""Acceptance and property tests for filling in a form, bound to specs/karna/blanketter.feature.

The spec leaves some things open. These tests settle them as follows.

Call and result (``my_accountant.forms.fill``):

- ``fill(form, year, balances, answers, previous, archive) -> FilledForm``. ``form`` is the form
  code, ``balances`` maps ``AccountNumber`` to ``Balance``, ``answers`` maps a name to a
  ``Decimal`` and ``previous`` is a sequence of ``FilledForm``. The period is the tax period of
  ``year.end`` and the months are the months of ``year``, never an assumed twelve.
- Balances are debit minus credit, so liabilities and income are negative. A rule flips the sign.
- ``FilledForm``: ``form`` (FormDefinition), ``year``, ``period``, ``fields`` (every field of the
  index, in the order of the index), ``missing``, ``problems`` and ``balance_difference``.
- ``FilledField``: ``key``, ``definition`` (the FieldDefinition used, which is the "version", or
  None), ``plus``, ``minus`` (``Money`` for SEK, ``Decimal`` for KWH and CHECK, None when the box
  is empty), ``value`` (the ``Decimal`` other fields count with, or None), ``status``, ``trace``.
- ``trace``: ``accounts`` (account to Balance, only accounts with a balance that the rule read),
  ``fields``, ``previous`` (last year's fields), ``parameters`` (the TaxParameter objects used),
  ``answers``, ``year_months`` and ``source``.
- An unverified period raises ``FillError`` (a ValueError) with ``code == "NOT_VERIFIED"``, an
  unknown form ``UNKNOWN_FORM``.

Boxes:

- One box: the value of the rule stands in that box, with its sign.
- Two boxes: a positive value in plus, a negative one with the sign flipped in minus. But when the
  outermost step of the rule is ``Difference(a, b)``, ``a`` stands in plus and ``b`` in minus, each
  cut to whole kronor, and ``value`` is plus minus minus. A negative ``a`` or ``b`` lands with the
  sign flipped in the other box. A net amount in one of the boxes is ``Sum(Difference(a, b))``.

Status:

- With a rule: ``COMPUTED``. When it leaves nothing for any box: ``EMPTY``, ``value`` 0, trace
  kept. Two equal sides of a ``Difference`` still fill both boxes.
- Without a rule: an answer named as the field key gives ``ANSWERED`` (also zero), else
  ``NEEDS_ANSWER``.
- ``preprinted``: the same calculation, but with a value, also zero, the status is ``PREPRINTED``.
- An answer to a field with a rule never overrides the calculation.
- The rule reads a missing answer, or a field of last year or of another form that is not in
  ``previous``: ``NEEDS_ANSWER``. Last year's field can be answered instead, under the name that
  ``describe`` gives it, "förra årets ink2 4.16".
- No definition for the period, no box, or a parameter that is missing or conflicting:
  ``NOT_DEFINED``.
- A field that builds on a field with ``NEEDS_ANSWER`` or ``NOT_DEFINED`` gets the same status,
  even if a ``When`` would not choose that branch. With both, ``NOT_DEFINED``. No value, no boxes.
- Division by zero: ``NEEDS_ANSWER`` and a problem ``DIVISION_BY_ZERO``. A cycle: ``NOT_DEFINED``
  and a problem ``CYCLE``.
- ``missing`` lists only the roots, in index order, each with ``key``, ``status``, ``needs`` (the
  bare names: answer, field key, "förra årets ..." or parameter) and ``questions``.

``previous`` holds forms of the same financial year (other forms) and of the year that ended the
day before ``year.start``. Other years are ignored. Of two forms that disagree neither is chosen.

``problems`` have ``code``, ``message``, ``account`` (or None) and ``keys``. ``UNMAPPED_ACCOUNT``:
a closing balance that no field of an account statement (part ``INK2R`` or ``NE``) reads. The
change of the year counts as read on the income statement only, the opening balance never.
``ACCOUNT_USED_TWICE``: two such fields read it. ``Accounts.excluding`` is respected.

``balance_difference``: the ``value`` of the INK2R fields that read class 1 minus that of the
fields that read class 2, as ``Money``. None if one of them has no value, if there are none, or
if a class 1 or 2 account is unmapped while some field of the form is not defined.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal
from random import Random

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.forms import (
    AccountRange,
    Accounts,
    Answer,
    Archive,
    Balance,
    Box,
    Comparison,
    Constant,
    Difference,
    Example,
    Field,
    FieldDefinition,
    FieldKey,
    FormDefinition,
    Inputs,
    Max,
    Measure,
    Parameter,
    Product,
    Quotient,
    Rule,
    Sum,
    TaxParameter,
    TaxPeriod,
    Unit,
    VerifiedPeriod,
    When,
    YearMonths,
    check,
    evaluate,
)
from my_accountant.forms.fill import FilledField, FilledForm, FillError, fill
from my_accountant.forms.rules import walk
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, YearDeviation

scenarios("karna/blanketter.feature")

SOURCE = "SKV 294 utgåva 25"
RATE = "statslåneräntan"
RAISE = "uppräkning av periodiseringsfond 2020"
LAST_DEFICIT = "förra årets ink2 4.16"
TAX_DEPRECIATION = "skattemässig avskrivning"
REVERSED_FUND = "återförd periodiseringsfond 2020"
ADJUSTMENT = "andra justeringar"

PLUS = frozenset({Box.PLUS})
MINUS = frozenset({Box.MINUS})
BOTH = frozenset({Box.PLUS, Box.MINUS})


def key(text: str) -> FieldKey:
    return FieldKey.parse(text)


def number(value: int | str) -> Decimal:
    return Decimal(value)


def sek(amount: int | str) -> Money:
    return Money.from_decimal(Decimal(amount))


def year_of(
    start: str, end: str, form: CompanyForm = CompanyForm.AB, dev: YearDeviation | None = None
) -> FinancialYear:
    return FinancialYear(date.fromisoformat(start), date.fromisoformat(end), form, dev)


def calendar_year(year: int, form: CompanyForm = CompanyForm.AB) -> FinancialYear:
    return year_of(f"{year}-01-01", f"{year}-12-31", form)


Y2024 = calendar_year(2024)
Y2025 = calendar_year(2025)
Y2026 = calendar_year(2026)
E2025 = calendar_year(2025, CompanyForm.EF)


def books(closing: Mapping[int, int | str]) -> dict[AccountNumber, Balance]:
    return {AccountNumber(n): Balance(Money(0), sek(v)) for n, v in closing.items()}


def reads(
    first: int,
    last: int,
    measure: Measure = Measure.CLOSING,
    excluding: tuple[tuple[int, int], ...] = (),
) -> Accounts:
    skipped = tuple(AccountRange(AccountNumber(a), AccountNumber(b)) for a, b in excluding)
    return Accounts((AccountRange(AccountNumber(first), AccountNumber(last)),), skipped, measure)


def flip(rule: Rule) -> Rule:
    return Product(Constant(number(-1)), rule)


def parameter(name: str, value: str, first: int, last: int | None) -> TaxParameter:
    return TaxParameter(name, Decimal(value), "andel", first, last, "Riksgälden")


RATE_2025 = parameter(RATE, "0.0196", 2025, 2025)
RATE_2026 = parameter(RATE, "0.0255", 2026, 2026)
RAISE_FROM_2025 = parameter(RAISE, "0.04", 2025, None)
PARAMETERS = (RATE_2025, RATE_2026, RAISE_FROM_2025)


def define(
    name: str,
    rule: Rule | None = None,
    *,
    part: str = "INK2S",
    boxes: frozenset[Box] = PLUS,
    unit: Unit = Unit.SEK,
    valid_from: TaxPeriod | int = 2025,
    valid_to: TaxPeriod | int | None = None,
    preprinted: bool = False,
) -> FieldDefinition:
    examples: tuple[Example, ...] = ()
    if rule is not None:
        nodes = list(walk(rule))
        example = Inputs(
            fields={n.key: number(100) for n in nodes if isinstance(n, Field)},
            previous={n.key: number(100) for n in nodes if isinstance(n, Field)},
            answers={n.name: number(100) for n in nodes if isinstance(n, Answer)},
            parameters={p.name: p.value for p in (RATE_2025, RAISE_FROM_2025)},
            year_months=12,
        )
        result = evaluate(rule, example)
        if isinstance(result, Decimal):
            examples = (Example(example, result),)
    return FieldDefinition(
        key=key(name),
        label=f"Fält {name}",
        part=part,
        unit=unit,
        boxes=boxes,
        valid_from=valid_from,
        valid_to=valid_to,
        guidance="Kort vägledning.",
        source=f"{SOURCE}, {name}",
        rule=rule,
        preprinted=preprinted,
        questions=(f"Vad är {name}?",) if rule is None else (),
        examples=examples,
        sru=None,
    )


def statement(name: str, rule: Rule, boxes: frozenset[Box] = PLUS) -> FieldDefinition:
    """A field of the balance sheet or the income statement."""
    return define(name, rule, part="INK2R", boxes=boxes)


def total(*names: str) -> Rule:
    return Sum(*(Field(name) for name in names))


RESULT_ACCOUNTS = reads(3000, 8989)
ZERO = Constant(number(0))
# The taxable result, before it is split into surplus (4.15) and deficit (4.16).
NET = Difference(
    total(
        *(
            f"ink2 {p}"
            for p in ("4.1", "4.3a", "4.3c", "4.6a", "4.6d", "4.8a", "4.9", "4.13", "4.14c")
        )
    ),
    total("ink2 4.2", "ink2 4.4", "ink2 4.14a"),
)

# In the order of the form, so page 1 comes before the fields it builds on.
DEFINITIONS: tuple[FieldDefinition, ...] = (
    define("ink2 1.1", Field("ink2 4.15"), part="INK2"),
    define("ink2 1.2", total("ink2 4.16", "ink2 4.14c"), part="INK2", boxes=MINUS),
    define("ink2 1.4", part="INK2", preprinted=True),
    define("ink2 1.16", part="INK2", unit=Unit.KWH),
    define("ink2 övriga-upplysningar", part="INK2", unit=Unit.CHECK),
    statement("ink2 2.4", reads(1200, 1299)),
    statement("ink2 2.26", reads(1900, 1999)),
    statement("ink2 2.27", flip(reads(2080, 2089))),
    statement("ink2 2.28", flip(reads(2090, 2099))),
    statement("ink2 2.30", flip(reads(2110, 2139))),
    statement("ink2 2.45", flip(reads(2440, 2449))),
    statement("ink2 2.50", flip(reads(2600, 2999, excluding=((2850, 2859),)))),
    statement("ink2 3.1", flip(reads(3000, 3799))),
    statement("ink2 3.7", reads(5000, 6999), MINUS),
    statement("ink2 3.9", reads(7830, 7839), MINUS),
    statement("ink2 3.17", flip(reads(8300, 8399))),
    statement("ink2 3.25", reads(8900, 8989), MINUS),
    define("ink2 4.1", Max(ZERO, flip(RESULT_ACCOUNTS))),
    define("ink2 4.2", Max(ZERO, RESULT_ACCOUNTS), boxes=MINUS),
    define("ink2 4.3a", reads(8900, 8989)),
    define("ink2 4.3c"),
    define("ink2 4.4", flip(reads(8314, 8314)), boxes=MINUS),
    define(
        "ink2 4.6a",
        Product(
            flip(reads(2110, 2139, Measure.OPENING)),
            Parameter(RATE),
            Quotient(YearMonths(), Constant(number(12))),
        ),
        valid_to=2026,
    ),
    define("ink2 4.6d", Product(Answer(REVERSED_FUND), Parameter(RAISE))),
    define("ink2 4.8a"),
    define("ink2 4.9", Difference(reads(7830, 7839), Answer(TAX_DEPRECIATION)), boxes=BOTH),
    define("ink2 4.13", Answer(ADJUSTMENT), boxes=BOTH),
    define("ink2 4.14a", Field("ink2 4.16", previous_year=True), boxes=MINUS),
    define("ink2 4.14c"),
    define("ink2 4.15", Max(ZERO, NET)),
    define("ink2 4.16", Max(ZERO, flip(NET)), boxes=MINUS),
    define("ink2 4.19", reads(7830, 7839)),
)

NE_DEFINITIONS = (
    define("ne r1", flip(reads(3000, 3799)), part="NE"),
    define("ne r6", reads(5000, 6999), part="NE", boxes=MINUS),
    # One net amount, so the difference is not the outermost step.
    define("ne r47", Sum(Difference(Field("ne r1"), Field("ne r6"))), part="NE", boxes=BOTH),
    define("ink1 10.1", Max(ZERO, Field("ne r47")), part="INK1"),
)

DEFAULT_ANSWERS = {
    name: number(0)
    for name in (
        "ink2 1.4",
        "ink2 1.16",
        "ink2 övriga-upplysningar",
        "ink2 4.3c",
        "ink2 4.8a",
        "ink2 4.14c",
        REVERSED_FUND,
        TAX_DEPRECIATION,
        ADJUSTMENT,
        LAST_DEFICIT,
    )
}


def form_of(
    code: str, company: CompanyForm, fields: Sequence[FieldKey], verified: Sequence[str]
) -> FormDefinition:
    return FormDefinition(
        code=code,
        name=code.upper(),
        company_forms=frozenset({company}),
        parts=("INK2", "INK2R", "INK2S", "NE", "INK1"),
        deadline_rules=("R-FRIST-10",),
        index={k: f"Fält {k}" for k in fields},
        verified_periods=tuple(VerifiedPeriod(TaxPeriod.parse(p), SOURCE) for p in verified),
    )


def archive(
    *extra: FieldDefinition,
    without: Sequence[str] = (),
    parameters: tuple[TaxParameter, ...] = PARAMETERS,
) -> Archive:
    """The default definitions; ``extra`` replaces those with the same key or adds new ones."""
    defined = (*DEFINITIONS, *NE_DEFINITIONS)
    replaced = {d.key for d in extra}
    removed = {key(name) for name in without}
    fields = (*(d for d in defined if d.key not in replaced | removed), *extra)
    index = list(dict.fromkeys(d.key for d in (*defined, *extra)))
    verified = ("2025P4", "2026P2", "2026P4")
    forms = tuple(
        form_of(code, company, [k for k in index if k.form == code], verified)
        for code, company in (
            ("ink2", CompanyForm.AB),
            ("ne", CompanyForm.EF),
            ("ink1", CompanyForm.EF),
        )
    )
    return Archive(forms=forms, fields=fields, parameters=parameters)


def filled_in(
    balances: Mapping[AccountNumber, Balance] | None = None,
    answers: Mapping[str, Decimal] | None = None,
    *,
    form: str = "ink2",
    year: FinancialYear = Y2025,
    previous: Sequence[FilledForm] = (),
    known: Archive | None = None,
    unanswered: Sequence[str] = (),
) -> FilledForm:
    given_answers = {**DEFAULT_ANSWERS, **(answers or {})}
    for name in unanswered:
        del given_answers[name]
    return fill(form, year, balances or {}, given_answers, previous, known or archive())


def at(filled: FilledForm, name: str) -> FilledField:
    return filled.fields[key(name)]


def status(filled: FilledForm, name: str) -> str:
    return str(at(filled, name).status)


def boxes_of(filled: FilledForm, name: str) -> tuple[object, object]:
    result = at(filled, name)
    return result.plus, result.minus


def codes(filled: FilledForm) -> list[str]:
    return [str(problem.code) for problem in filled.problems]


def missing_of(filled: FilledForm) -> list[str]:
    return [str(item.key) for item in filled.missing]


def assert_lacks(filled: FilledForm, name: str, expected: str) -> None:
    result = at(filled, name)
    assert str(result.status) == expected, name
    assert (result.plus, result.minus, result.value) == (None, None, None), name


# --- Scenarios ---


@dataclass
class Ctx:
    closing: dict[int, int] = field(default_factory=lambda: {})
    opening: dict[int, int] = field(default_factory=lambda: {})
    answers: dict[str, Decimal] = field(default_factory=lambda: {})
    unanswered: list[str] = field(default_factory=lambda: [])
    without: list[str] = field(default_factory=lambda: [])
    year: FinancialYear = Y2025
    split: tuple[int, int] | None = None
    filled: FilledForm | None = None
    before: FilledForm | None = None

    def fill(self) -> FilledForm:
        numbers = {*self.opening, *self.closing}
        balances = {
            AccountNumber(n): Balance(sek(self.opening.get(n, 0)), sek(self.closing.get(n, 0)))
            for n in numbers
        }
        return filled_in(
            balances,
            self.answers,
            year=self.year,
            known=archive(without=self.without),
            unanswered=self.unanswered,
        )

    @property
    def result(self) -> FilledForm:
        assert self.filled is not None
        return self.filled


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given("ett arkiv med definitioner för de fält på INK2 som scenariot nämner")
def _() -> None:
    assert archive().forms


@given(
    parsers.parse(
        "överskottet {surplus:d}, underskottet {deficit:d} och spärrat underskott {blocked:d}"
    )
)
def _(ctx: Ctx, surplus: int, deficit: int, blocked: int) -> None:
    # The blocked deficit is added back in 4.14c, so the books carry the rest.
    result = surplus - deficit - blocked
    ctx.closing = {3001: -result} if result >= 0 else {5010: -result}
    ctx.answers["ink2 4.14c"] = number(blocked)
    ctx.split = (surplus, deficit)


@given(parsers.parse("periodiseringsfonder på {amount:d} kr vid beskattningsårets ingång"))
def _(ctx: Ctx, amount: int) -> None:
    ctx.opening[2123] = -amount
    ctx.closing[2123] = -amount


@given(parsers.parse('ett tolv månader långt beskattningsår som går ut "{end}"'))
def _(ctx: Ctx, end: str) -> None:
    last = date.fromisoformat(end)
    start = date(last.year - 1, last.month + 1, 1) if last.month < 12 else date(last.year, 1, 1)
    ctx.year = FinancialYear(start, last, CompanyForm.AB)


@given(
    parsers.parse(
        "svaret att {amount:d} kr avsatt räkenskapsåret 2020 återförs räkenskapsåret 2026"
    )
)
def _(ctx: Ctx, amount: int) -> None:
    ctx.year = Y2026
    ctx.answers[REVERSED_FUND] = number(amount)


@given(parsers.parse("bokförda avskrivningar på inventarier på {amount:d} kr"))
def _(ctx: Ctx, amount: int) -> None:
    ctx.closing[7832] = amount


@given(parsers.parse("skattemässig restvärdesavskrivning på {amount:d} kr"))
def _(ctx: Ctx, amount: int) -> None:
    ctx.answers[TAX_DEPRECIATION] = number(amount)


@given(parsers.parse('att "{name}" inte är definierat i arkivet'))
def _(ctx: Ctx, name: str) -> None:
    ctx.without.append(name)


@given('att "ink2 1.1" hämtar "ink2 4.15", som står senare på blanketten och är ett överskott')
def _(ctx: Ctx) -> None:
    ctx.closing = {3001: -50000}
    index = list(archive().forms[0].index)
    assert index.index(key("ink2 1.1")) < index.index(key("ink2 4.15"))


@given("ett konto med saldo som inget fält tar med")
def _(ctx: Ctx) -> None:
    ctx.closing[1580] = 700


@given(parsers.parse('att "{name}" inte är besvarat'))
def _(ctx: Ctx, name: str) -> None:
    ctx.unanswered.append(name)


@given(parsers.parse("saldot {amount:d} kr på konto {account:d}"))
def _(ctx: Ctx, amount: int, account: int) -> None:
    ctx.closing[account] = amount


@when("blanketten fylls i")
def _(ctx: Ctx) -> None:
    ctx.filled = ctx.fill()


@when(parsers.parse('"{name}" ändras från 0 till {amount:d} kr och blanketten fylls i igen'))
def _(ctx: Ctx, name: str, amount: int) -> None:
    ctx.answers[name] = number(0)
    ctx.before = ctx.fill()
    ctx.answers[name] = number(amount)
    ctx.filled = ctx.fill()


@then(parsers.re(r'är "ink2 1\.1" (?P<page1>\d+) och "ink2 1\.2" (?P<page2>\d+)'))
def _(ctx: Ctx, page1: str, page2: str) -> None:
    assert ctx.split is not None
    assert (at(ctx.result, "ink2 4.15").value, at(ctx.result, "ink2 4.16").value) == ctx.split
    assert at(ctx.result, "ink2 1.1").value == number(page1)
    assert at(ctx.result, "ink2 1.2").value == number(page2)
    assert at(ctx.result, "ink2 1.1").plus == (sek(page1) if int(page1) else None)
    assert at(ctx.result, "ink2 1.2").minus == (sek(page2) if int(page2) else None)


@then(parsers.re(r'är "(?P<name>[^"]+)" (?P<amount>\d+)'))
def _(ctx: Ctx, name: str, amount: str) -> None:
    assert status(ctx.result, name) == "COMPUTED"
    assert at(ctx.result, name).plus == sek(amount)


@then(parsers.re(r'är "(?P<name>[^"]+)" plus (?P<plus>\d+) och minus (?P<minus>\d+)'))
def _(ctx: Ctx, name: str, plus: str, minus: str) -> None:
    assert boxes_of(ctx.result, name) == (sek(plus), sek(minus))
    assert at(ctx.result, name).value == int(plus) - int(minus)


@then(parsers.re(r'"(?P<name>[^"]+)" är (?P<amount>\d+)'))
def _(ctx: Ctx, name: str, amount: str) -> None:
    assert at(ctx.result, name).plus == sek(amount)


@then(parsers.parse('har "{name}" statusen "{expected}"'))
def _(ctx: Ctx, name: str, expected: str) -> None:
    assert_lacks(ctx.result, name, expected)


@then(parsers.re(r'"(?P<first>[^"]+)" och "(?P<second>[^"]+)" har statusen "(?P<expected>\w+)"'))
def _(ctx: Ctx, first: str, second: str, expected: str) -> None:
    assert_lacks(ctx.result, first, expected)
    assert_lacks(ctx.result, second, expected)


@then(parsers.parse('ökar både "{first}" och "{second}" med {amount:d} kr'))
def _(ctx: Ctx, first: str, second: str, amount: int) -> None:
    assert ctx.before is not None
    for name in (first, second):
        old, new = at(ctx.before, name).value, at(ctx.result, name).value
        assert old is not None and new is not None
        assert new - old == amount


@then(parsers.parse('rapporteras kontot med "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    (problem,) = ctx.result.problems
    assert str(problem.code) == code
    assert problem.account == AccountNumber(1580)
    assert "1580" in problem.message


@then(parsers.parse('visar spåret för "{name}" kontot {account:d} med saldot {amount:d} kr'))
def _(ctx: Ctx, name: str, account: int, amount: int) -> None:
    trace = at(ctx.result, name).trace
    assert dict(trace.accounts) == {AccountNumber(account): Balance(Money(0), sek(amount))}
    assert trace.source == f"{SOURCE}, {name}"


# --- Invariants ---

ore = st.integers(min_value=-(10**10), max_value=10**10)
SHEET = (1220, 1910, 1930, 2081, 2091, 2123, 2440, 2610, 2990)
INCOME = (3001, 3740, 5010, 6570, 7832, 8314, 8910)
sheets = st.fixed_dictionaries({n: ore for n in SHEET[:-1]})
incomes = st.dictionaries(st.sampled_from(INCOME), ore)
answered = st.fixed_dictionaries(
    {
        name: st.integers(min_value=0, max_value=10**8).map(lambda n: Decimal(n).scaleb(-2))
        for name in ("ink2 4.3c", "ink2 4.14c", TAX_DEPRECIATION, REVERSED_FUND, LAST_DEFICIT)
    }
)


def in_ore(accounts: Mapping[int, int]) -> dict[AccountNumber, Balance]:
    return {AccountNumber(n): Balance(Money(v), Money(v)) for n, v in accounts.items()}


@for_all(sheets)
def test_assets_equal_equity_and_liabilities_but_for_rounding(sheet: dict[int, int]) -> None:
    filled = filled_in(in_ore({**sheet, SHEET[-1]: -sum(sheet.values())}))
    assets = ("ink2 2.4", "ink2 2.26")
    owed = tuple(f"ink2 2.{n}" for n in (27, 28, 30, 45, 50))
    values = {name: at(filled, name).value for name in (*assets, *owed)}
    difference = sum(int(values[n] or 0) for n in assets) - sum(int(values[n] or 0) for n in owed)
    assert all(value is not None for value in values.values())
    assert filled.balance_difference == Money(difference * 100)
    assert abs(difference) <= len(values)
    assert codes(filled) == []


@for_all(incomes, sheets, answered)
def test_surplus_and_deficit_exclude_each_other_and_amounts_have_a_trace(
    income: dict[int, int], sheet: dict[int, int], answers: dict[str, Decimal]
) -> None:
    filled = filled_in(in_ore({**sheet, **income}), answers)
    surplus, deficit = boxes_of(filled, "ink2 4.15"), boxes_of(filled, "ink2 4.16")
    assert surplus == (None, None) or deficit == (None, None)
    for result in filled.fields.values():
        if (result.plus, result.minus) == (None, None):
            continue
        trace = result.trace
        assert trace.accounts or trace.fields or trace.previous or trace.answers, result.key
        assert trace.source, result.key


@for_all(incomes, sheets, answered, st.randoms(use_true_random=False))
def test_the_same_input_gives_the_same_form_in_any_order(
    income: dict[int, int], sheet: dict[int, int], answers: dict[str, Decimal], random: Random
) -> None:
    accounts = {**sheet, **income}
    first = filled_in(in_ore(accounts), answers)
    assert filled_in(in_ore(accounts), answers) == first

    known = archive()
    definitions = random.sample(known.fields, len(known.fields))
    forms = tuple(
        replace(f, index=dict(random.sample(list(f.index.items()), len(f.index))))
        for f in known.forms
    )
    shuffled = Archive(forms, tuple(definitions), known.parameters)
    order = random.sample(list(accounts), len(accounts))
    other = filled_in(in_ore({n: accounts[n] for n in order}), answers, known=shuffled)

    def amounts(filled: FilledForm) -> dict[FieldKey, object]:
        return {k: (f.plus, f.minus, f.value, str(f.status)) for k, f in filled.fields.items()}

    assert amounts(other) == amounts(first)
    assert list(other.fields) == list(shuffled.forms[0].index)
    assert other.balance_difference == first.balance_difference


# --- Rules from the spec without a scenario ---


def test_the_archive_of_the_tests_is_valid() -> None:
    known = archive()
    for definition in known.fields:
        others = tuple(d for d in known.fields if d is not definition)
        assert check(definition, replace(known, fields=others)) == [], definition.key


def test_the_form_holds_every_field_of_the_index_in_order_with_its_definition() -> None:
    known = archive()
    filled = filled_in(known=known)
    assert filled.form == known.forms[0]
    assert filled.year == Y2025
    assert filled.period == TaxPeriod(2025, 4)
    assert list(filled.fields) == list(known.forms[0].index)
    assert all(k == f.key and f.definition is not None for k, f in filled.fields.items())
    assert at(filled, "ink2 4.15").definition in known.fields
    assert list(filled.missing) == []
    assert codes(filled) == []


@pytest.mark.parametrize(
    ("form", "year", "code"),
    [("ink2", calendar_year(2027), "NOT_VERIFIED"), ("ink9", Y2025, "UNKNOWN_FORM")],
)
def test_an_unverified_period_and_an_unknown_form_are_refused(
    form: str, year: FinancialYear, code: str
) -> None:
    with pytest.raises(FillError) as refused:
        filled_in(form=form, year=year)
    assert str(refused.value.code) == code
    assert isinstance(refused.value, ValueError)


def test_a_single_box_keeps_the_sign_of_the_rule() -> None:
    filled = filled_in(books({1930: "-12.90", 5010: -300}))
    assert boxes_of(filled, "ink2 2.26") == (sek(-12), None)
    assert boxes_of(filled, "ink2 3.7") == (None, sek(-300))
    assert at(filled, "ink2 3.7").value == -300


@pytest.mark.parametrize(
    ("answer", "plus", "minus", "value"), [("700.90", 700, None, 700), ("-700.90", None, 700, -700)]
)
def test_the_sign_chooses_between_two_boxes(
    answer: str, plus: int | None, minus: int | None, value: int
) -> None:
    expected = tuple(None if n is None else sek(n) for n in (plus, minus))
    computed = filled_in(answers={ADJUSTMENT: number(answer)})
    assert boxes_of(computed, "ink2 4.13") == expected
    assert at(computed, "ink2 4.13").value == value
    answered_field = filled_in(
        answers={"ink2 4.13": number(answer)}, known=archive(define("ink2 4.13", boxes=BOTH))
    )
    assert status(answered_field, "ink2 4.13") == "ANSWERED"
    assert boxes_of(answered_field, "ink2 4.13") == expected


@pytest.mark.parametrize(
    ("booked", "tax", "plus", "minus", "value"),
    [
        # Each side is cut by itself: 100.10 - 50.90 alone would give 49.
        ("100.10", "50.90", 100, 50, 50),
        ("100", "0", 100, None, 100),
        ("0", "80", None, 80, -80),
        ("-100", "50", None, 150, -150),
        ("100", "-50", 150, None, 150),
        ("-100", "-30", 30, 100, -70),
        ("500", "500", 500, 500, 0),
    ],
)
def test_a_difference_fills_one_box_with_each_side(
    booked: str, tax: str, plus: int | None, minus: int | None, value: int
) -> None:
    filled = filled_in(books({7832: booked}), {TAX_DEPRECIATION: number(tax)})
    expected = tuple(None if n is None else sek(n) for n in (plus, minus))
    assert boxes_of(filled, "ink2 4.9") == expected
    assert at(filled, "ink2 4.9").value == value
    assert status(filled, "ink2 4.9") == "COMPUTED"


def test_a_zero_value_is_empty_and_keeps_its_trace() -> None:
    filled = filled_in(books({7832: "0.30", 1930: "0.40"}), {TAX_DEPRECIATION: number(0)})
    for name in ("ink2 4.9", "ink2 2.26", "ink2 4.1"):
        assert status(filled, name) == "EMPTY", name
        assert boxes_of(filled, name) == (None, None), name
        assert at(filled, name).value == 0, name
    assert AccountNumber(7832) in at(filled, "ink2 4.9").trace.accounts
    assert at(filled, "ink2 4.9").trace.answers == {TAX_DEPRECIATION: 0}


def test_a_question_is_answered_under_the_key_of_the_field() -> None:
    filled = filled_in(answers={"ink2 4.3c": number("1200.90")})
    assert status(filled, "ink2 4.3c") == "ANSWERED"
    assert at(filled, "ink2 4.3c").plus == sek(1200)
    assert at(filled, "ink2 4.3c").value == 1200
    assert at(filled, "ink2 4.3c").trace.answers == {"ink2 4.3c": number("1200.90")}
    assert status(filled, "ink2 4.8a") == "ANSWERED"  # also an answer of zero
    assert boxes_of(filled, "ink2 4.8a") == (None, None)
    assert at(filled, "ink2 4.8a").value == 0


def test_energy_and_check_boxes_are_not_money() -> None:
    filled = filled_in(answers={"ink2 1.16": number(5000), "ink2 övriga-upplysningar": number(1)})
    for name, expected in (("ink2 1.16", 5000), ("ink2 övriga-upplysningar", 1)):
        assert isinstance(at(filled, name).plus, Decimal), name
        assert at(filled, name).plus == expected


def test_a_preprinted_value_is_marked_for_comparison() -> None:
    asked = filled_in(unanswered=["ink2 1.4"])
    assert_lacks(asked, "ink2 1.4", "NEEDS_ANSWER")
    told = filled_in(answers={"ink2 1.4": number(9000)})
    assert status(told, "ink2 1.4") == "PREPRINTED"
    assert at(told, "ink2 1.4").plus == sek(9000)
    computed = define("ink2 1.4", reads(1900, 1999), part="INK2", preprinted=True)
    from_books = filled_in(books({1930: 40}), known=archive(computed))
    assert status(from_books, "ink2 1.4") == "PREPRINTED"
    assert at(from_books, "ink2 1.4").plus == sek(40)


def test_an_answer_never_overrides_a_calculation() -> None:
    filled = filled_in(books({1930: 40}), {"ink2 2.26": number(999)})
    assert status(filled, "ink2 2.26") == "COMPUTED"
    assert at(filled, "ink2 2.26").value == 40


@pytest.mark.parametrize(
    ("year", "expected", "months"),
    [
        (year_of("2025-01-01", "2026-06-30", dev=YearDeviation.STARTED), 3825, 18),
        (year_of("2025-03-15", "2025-12-31", dev=YearDeviation.STARTED), 1633, 10),
    ],
)
def test_the_months_of_the_year_are_never_assumed_to_be_twelve(
    year: FinancialYear, expected: int, months: int
) -> None:
    balances = {AccountNumber(2123): Balance(sek(-100000), sek(-100000))}
    trace = at(filled_in(balances, year=year), "ink2 4.6a").trace
    assert at(filled_in(balances, year=year), "ink2 4.6a").value == expected
    assert trace.year_months == months


def test_the_trace_names_parameters_fields_and_accounts_with_a_balance() -> None:
    balances = {
        AccountNumber(2123): Balance(sek(-100000), sek(-100000)),
        AccountNumber(2124): Balance(Money(0), Money(0)),
        AccountNumber(3001): Balance(Money(0), sek(-500)),
    }
    filled = filled_in(balances)
    fund = at(filled, "ink2 4.6a").trace
    assert dict(fund.accounts) == {AccountNumber(2123): balances[AccountNumber(2123)]}
    assert list(fund.parameters) == [RATE_2025]
    assert fund.year_months == 12
    page1 = at(filled, "ink2 1.1").trace
    assert page1.fields == {key("ink2 4.15"): 2460}
    assert not page1.accounts


def test_the_definition_of_the_period_is_used() -> None:
    old = define("ink2 2.26", reads(1900, 1999), part="INK2R", valid_to=2025)
    new = define("ink2 2.26", flip(reads(1900, 1999)), part="INK2R", valid_from=2026)
    known = archive(old, new)
    for year, definition, value in ((Y2025, old, 40), (Y2026, new, -40)):
        result = at(filled_in(books({1930: 40}), year=year, known=known), "ink2 2.26")
        assert result.definition == definition
        assert result.value == value


@pytest.mark.parametrize(
    "known",
    [
        archive(define("ink2 4.6a", reads(2110, 2139), valid_to=2025)),
        archive(parameters=(RATE_2025, RAISE_FROM_2025)),
        archive(parameters=(*PARAMETERS, parameter(RATE, "0.03", 2026, 2026))),
    ],
    ids=["no-definition", "no-parameter", "conflicting-parameter"],
)
def test_competence_that_is_lacking_in_the_period_is_not_defined(known: Archive) -> None:
    filled = filled_in(year=Y2026, known=known)
    for name in ("ink2 4.6a", "ink2 4.15", "ink2 4.16", "ink2 1.1", "ink2 1.2"):
        assert_lacks(filled, name, "NOT_DEFINED")
    assert missing_of(filled) == ["ink2 4.6a"]
    (item,) = filled.missing
    assert str(item.status) == "NOT_DEFINED"


def test_a_missing_parameter_is_named() -> None:
    (item,) = filled_in(known=archive(parameters=(RAISE_FROM_2025,))).missing
    assert tuple(item.needs) == (RATE,)


def test_missing_lists_only_the_roots_in_index_order() -> None:
    filled = filled_in(unanswered=["ink2 4.3c", TAX_DEPRECIATION])
    assert missing_of(filled) == ["ink2 4.3c", "ink2 4.9"]
    first, second = filled.missing
    assert str(first.status) == str(second.status) == "NEEDS_ANSWER"
    assert tuple(first.needs) == ("ink2 4.3c",)
    assert tuple(first.questions) == ("Vad är ink2 4.3c?",)
    assert tuple(second.needs) == (TAX_DEPRECIATION,)
    assert tuple(second.questions) == ()
    assert_lacks(filled, "ink2 4.9", "NEEDS_ANSWER")
    assert_lacks(filled, "ink2 4.16", "NEEDS_ANSWER")


@pytest.mark.parametrize(
    ("operand", "without", "unanswered", "expected"),
    [
        ("ink2 4.8a", ["ink2 4.8a"], [], "NOT_DEFINED"),
        ("ink2 4.3c", [], ["ink2 4.3c"], "NEEDS_ANSWER"),
    ],
)
def test_a_branch_that_is_not_chosen_still_passes_on_the_status(
    operand: str, without: list[str], unanswered: list[str], expected: str
) -> None:
    guarded = define("ink2 4.17", When(ZERO, Comparison.GT, ZERO, Field(operand), ZERO))
    filled = filled_in(known=archive(guarded, without=without), unanswered=unanswered)
    assert_lacks(filled, "ink2 4.17", expected)


def test_not_defined_wins_over_needs_answer() -> None:
    filled = filled_in(known=archive(without=["ink2 4.8a"]), unanswered=["ink2 4.3c"])
    assert_lacks(filled, "ink2 4.15", "NOT_DEFINED")
    assert_lacks(filled, "ink2 1.1", "NOT_DEFINED")
    assert missing_of(filled) == ["ink2 4.3c", "ink2 4.8a"]


def test_a_division_by_zero_needs_an_answer() -> None:
    share = define("ink2 4.17", Quotient(Constant(number(10)), Answer("antal")))
    heir = define("ink2 4.18", Field("ink2 4.17"))
    filled = filled_in(answers={"antal": number(0)}, known=archive(share, heir))
    assert_lacks(filled, "ink2 4.17", "NEEDS_ANSWER")
    assert_lacks(filled, "ink2 4.18", "NEEDS_ANSWER")
    assert missing_of(filled) == ["ink2 4.17"]
    (problem,) = filled.problems
    assert str(problem.code) == "DIVISION_BY_ZERO"
    assert key("ink2 4.17") in problem.keys
    assert problem.account is None and problem.message


@pytest.mark.parametrize(
    "links", [[("4.17", "4.17")], [("4.17", "4.18"), ("4.18", "4.17")]], ids=["itself", "ring"]
)
def test_a_cycle_is_reported_and_never_followed_forever(links: list[tuple[str, str]]) -> None:
    ring = [define(f"ink2 {a}", Field(f"ink2 {b}")) for a, b in links]
    filled = filled_in(known=archive(*ring))
    for definition in ring:
        assert_lacks(filled, str(definition.key), "NOT_DEFINED")
    assert set(codes(filled)) == {"CYCLE"}
    assert {k for p in filled.problems for k in p.keys} >= {d.key for d in ring}
    assert status(filled, "ink2 4.15") != "NOT_DEFINED"


def test_last_years_deficit_is_taken_from_last_years_form() -> None:
    last_year = filled_in(books({5010: 800}), year=Y2025)
    filled = filled_in(year=Y2026, previous=[last_year], unanswered=[LAST_DEFICIT])
    assert status(filled, "ink2 4.14a") == "COMPUTED"
    assert boxes_of(filled, "ink2 4.14a") == (None, sek(800))
    assert at(filled, "ink2 4.14a").trace.previous == {key("ink2 4.16"): 800}
    assert at(filled, "ink2 4.16").value == 800
    # An answer does not replace the form that is there.
    told = filled_in(year=Y2026, previous=[last_year], answers={LAST_DEFICIT: number(5)})
    assert at(told, "ink2 4.14a").value == 800


def test_last_years_field_can_be_answered_instead() -> None:
    asked = filled_in(unanswered=[LAST_DEFICIT])
    assert_lacks(asked, "ink2 4.14a", "NEEDS_ANSWER")
    (item,) = asked.missing
    assert tuple(item.needs) == (LAST_DEFICIT,)
    told = filled_in(answers={LAST_DEFICIT: number(300)})
    assert status(told, "ink2 4.14a") == "COMPUTED"
    assert at(told, "ink2 4.14a").minus == sek(300)
    assert at(told, "ink2 4.14a").trace.answers == {LAST_DEFICIT: 300}


def test_other_years_are_not_last_year() -> None:
    since_2024 = define("ink2 4.16", reads(5000, 6999), boxes=MINUS, valid_from=2024)
    known = archive(since_2024)
    verified = VerifiedPeriod(TaxPeriod(2024, 4), SOURCE)
    known = replace(
        known,
        forms=tuple(
            replace(f, verified_periods=(*f.verified_periods, verified)) for f in known.forms
        ),
    )
    two_years_ago = filled_in(books({5010: 800}), year=Y2024, known=known)
    assert at(two_years_ago, "ink2 4.16").value == 800
    same_year = filled_in(books({5010: 900}), year=Y2026, known=known)
    for wrong in (two_years_ago, same_year):
        filled = filled_in(year=Y2026, previous=[wrong], unanswered=[LAST_DEFICIT], known=known)
        assert_lacks(filled, "ink2 4.14a", "NEEDS_ANSWER")


def test_a_field_without_a_value_last_year_is_not_read_as_zero() -> None:
    last_year = filled_in(year=Y2025, unanswered=["ink2 4.3c"])
    filled = filled_in(year=Y2026, previous=[last_year], unanswered=[LAST_DEFICIT])
    assert_lacks(filled, "ink2 4.14a", "NEEDS_ANSWER")


def test_ink1_reads_a_field_on_the_ne_of_the_same_year() -> None:
    accounts = books({3001: -900, 5010: 250})
    ne = filled_in(accounts, form="ne", year=E2025)
    assert boxes_of(ne, "ne r47") == (sek(650), None)
    filled = filled_in(form="ink1", year=E2025, previous=[ne])
    assert at(filled, "ink1 10.1").value == 650
    assert at(filled, "ink1 10.1").trace.fields == {key("ne r47"): 650}
    assert filled.balance_difference is None


def test_another_form_that_is_not_given_is_not_computed_silently() -> None:
    filled = filled_in(form="ink1", year=E2025)
    assert_lacks(filled, "ink1 10.1", "NEEDS_ANSWER")
    (item,) = filled.missing
    assert tuple(item.needs) == ("ne r47",)


@pytest.mark.parametrize(
    ("balances", "expected"),
    [
        ({1930: 700}, []),
        ({1580: 700}, [1580]),
        ({2850: -700}, [2850]),  # excluded from the only field whose range holds it
        ({1580: "0.01", 4010: 5}, [1580, 4010]),
    ],
)
def test_a_balance_that_no_statement_field_reads_is_unmapped(
    balances: dict[int, int | str], expected: list[int]
) -> None:
    # 4.20 is not part of the statements, so it maps nothing.
    other = define("ink2 4.20", reads(1000, 2999))
    filled = filled_in(books(balances), known=archive(other))
    assert codes(filled) == ["UNMAPPED_ACCOUNT"] * len(expected)
    found = [p.account.value for p in filled.problems if p.account is not None]
    assert sorted(found) == expected
    assert all(not p.keys for p in filled.problems)


def test_an_account_without_a_closing_balance_needs_no_field() -> None:
    filled = filled_in({AccountNumber(1580): Balance(sek(700), Money(0))})
    assert codes(filled) == []


def test_an_account_on_two_statement_fields_is_used_twice() -> None:
    again = statement("ink2 2.19", reads(1930, 1930))
    elsewhere = define("ink2 4.20", reads(1900, 1999))
    filled = filled_in(books({1930: 700, 1910: 5}), known=archive(again, elsewhere))
    (problem,) = filled.problems
    assert str(problem.code) == "ACCOUNT_USED_TWICE"
    assert problem.account == AccountNumber(1930)
    assert set(problem.keys) == {key("ink2 2.26"), key("ink2 2.19")}


def test_the_difference_from_rounding_is_reported() -> None:
    filled = filled_in(books({1930: 100, 2081: "-50.50", 2440: "-49.50"}))
    assert filled.balance_difference == sek(1)
    assert filled_in().balance_difference == Money(0)


def test_no_difference_is_claimed_when_a_field_of_the_balance_sheet_lacks_a_value() -> None:
    asked = statement("ink2 2.50", Sum(flip(reads(2600, 2999)), Answer("övrig skuld")))
    assert filled_in(known=archive(asked)).balance_difference is None


def test_an_amount_without_a_box_is_never_lost_in_silence() -> None:
    boxless = define("ink2 4.17", reads(1900, 1999), boxes=frozenset())
    builds_on = define("ink2 4.18", Field("ink2 4.17"))
    filled = filled_in(books({1930: 500}), known=archive(boxless, builds_on))
    assert_lacks(filled, "ink2 4.17", "NOT_DEFINED")
    assert_lacks(filled, "ink2 4.18", "NOT_DEFINED")
    (item,) = filled.missing
    assert (item.key, tuple(item.needs)) == (key("ink2 4.17"), ("rutor",))


def test_a_preprinted_field_computed_to_zero_is_still_compared() -> None:
    field_ = define("ink2 1.4", reads(1900, 1999), part="INK2", preprinted=True)
    filled = filled_in(known=archive(field_))
    assert status(filled, "ink2 1.4") == "PREPRINTED"
    assert at(filled, "ink2 1.4").value == 0


def test_forms_that_disagree_give_a_question_and_no_choice() -> None:
    one, other = filled_in(books({5010: 800})), filled_in(books({5010: 900}))
    # Without the definition the deficit has no value, which also disagrees with 800.
    lacking = filled_in(books({5010: 800}), known=archive(without=["ink2 4.16"]))
    for previous in ([one, other], [other, one], [one, lacking], [lacking, one]):
        filled = filled_in(year=Y2026, previous=previous, unanswered=[LAST_DEFICIT])
        assert_lacks(filled, "ink2 4.14a", "NEEDS_ANSWER")
        assert tuple(filled.missing[0].needs) == (LAST_DEFICIT,)
    same = filled_in(year=Y2026, previous=[one, one], unanswered=[LAST_DEFICIT])
    assert at(same, "ink2 4.14a").value == 800


@pytest.mark.parametrize(
    ("account", "measure", "expected"),
    [
        (1580, Measure.CLOSING, []),
        (1580, Measure.OPENING, ["UNMAPPED_ACCOUNT"]),
        (1580, Measure.CHANGE, ["UNMAPPED_ACCOUNT"]),
        (4010, Measure.CHANGE, []),
        # Already on 2.26, which reads the closing balance.
        (1930, Measure.OPENING, []),
        (1930, Measure.CLOSING, ["ACCOUNT_USED_TWICE"]),
    ],
)
def test_only_a_field_that_shows_the_closing_balance_maps_the_account(
    account: int, measure: Measure, expected: list[str]
) -> None:
    extra = statement("ink2 2.19", reads(account, account, measure))
    assert codes(filled_in(books({account: 700}), known=archive(extra))) == expected


def test_accounts_are_checked_when_only_the_fields_name_the_statement() -> None:
    known = archive()
    known = replace(known, forms=tuple(replace(f, parts=("INK2",)) for f in known.forms))
    assert codes(filled_in(books({1580: 700}), known=known)) == ["UNMAPPED_ACCOUNT"]


def test_no_difference_is_claimed_when_an_undefined_field_may_hold_an_account() -> None:
    sheet = books({1930: 100, 2081: -100})
    hidden = filled_in(sheet, known=archive(without=["ink2 2.26"]))
    assert codes(hidden) == ["UNMAPPED_ACCOUNT"]
    assert hidden.balance_difference is None
    # Every account is mapped, so the undefined field hides nothing.
    other = filled_in(sheet, known=archive(without=["ink2 4.8a"]))
    assert other.balance_difference == Money(0)
