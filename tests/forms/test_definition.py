"""Acceptance and property tests for form rules, bound to specs/karna/blankettregler.feature.

The public names are imported from ``my_accountant.forms``, so the split between
``definition.py`` and ``rules.py`` is left to the implementation.

``evaluate`` returns a whole number of the field's unit as a ``Decimal``. Account
balances enter a rule with the sign they have in ``Inputs``; no rule flips a sign.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal
from itertools import pairwise, product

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
    FormError,
    FormErrorCode,
    Inputs,
    Max,
    Measure,
    Min,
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
    describe,
    evaluate,
)
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money

scenarios("karna/blankettregler.feature")

SOURCE = "SKV 294 utgåva 25"
RATE = "statslåneräntan"


def key(text: str) -> FieldKey:
    return FieldKey.parse(text)


def number(value: int | str) -> Decimal:
    return Decimal(value)


def kronor(amount: int) -> Money:
    return Money(amount * 100)


def accounts(
    first: int,
    last: int,
    measure: Measure = Measure.CLOSING,
    excluding: tuple[AccountRange, ...] = (),
) -> Accounts:
    return Accounts(
        ranges=(AccountRange(AccountNumber(first), AccountNumber(last)),),
        excluding=excluding,
        measure=measure,
    )


def definition(
    name: str,
    rule: Rule | None,
    examples: tuple[Example, ...] = (),
    *,
    valid_from: TaxPeriod | int = 2025,
    valid_to: TaxPeriod | int | None = None,
    unit: Unit = Unit.SEK,
    source: str = SOURCE,
) -> FieldDefinition:
    return FieldDefinition(
        key=key(name),
        label=f"Fält {name}",
        part="INK2R",
        unit=unit,
        boxes=frozenset({Box.PLUS}),
        valid_from=valid_from,
        valid_to=valid_to,
        guidance="Kort vägledning.",
        source=source,
        rule=rule,
        preprinted=False,
        questions=(),
        examples=examples,
        sru=None,
    )


def fetch(name: str, other: str, *, previous_year: bool = False) -> FieldDefinition:
    """A field that takes the value of another field, with a correct example."""
    values: Mapping[FieldKey, Decimal] = {key(other): number(500)}
    inputs = Inputs(previous=values) if previous_year else Inputs(fields=values)
    return definition(
        name, Field(other, previous_year=previous_year), (Example(inputs, number(500)),)
    )


def parameter(name: str, value: str, year: int) -> TaxParameter:
    return TaxParameter(
        name=name,
        value=Decimal(value),
        unit="andel",
        valid_from=year,
        valid_to=year,
        source="Riksgälden",
    )


def form(code: str, *fields: str) -> FormDefinition:
    return FormDefinition(
        code=code,
        name=code.upper(),
        company_forms=frozenset({CompanyForm.AB}),
        parts=("INK2R", "INK2S"),
        deadline_rules=("R-FRIST-10",),
        index={key(name): f"Fält {name}" for name in fields},
        verified_periods=(VerifiedPeriod(TaxPeriod(2025, 4), SOURCE),),
    )


def archive(*fields: FieldDefinition, parameters: tuple[TaxParameter, ...] = ()) -> Archive:
    ink2 = form("ink2", "ink2 1.1", "ink2 1.16", "ink2 4.3c", "ink2 4.6a", "ink2 4.15")
    x = form("x", "x 1", "x 22", "x 43", "x 55")
    return Archive(forms=(ink2, x), fields=fields, parameters=parameters)


def codes(errors: list[FormError]) -> set[FormErrorCode]:
    return {error.code for error in errors}


def value_of(rule: Rule, inputs: Inputs | None = None) -> Decimal:
    result = evaluate(rule, inputs or Inputs())
    assert isinstance(result, Decimal), result
    return result


def errors_of(rule: Rule, inputs: Inputs | None = None) -> list[FormError]:
    result = evaluate(rule, inputs or Inputs())
    assert isinstance(result, list), result
    assert result
    return result


def rate_rule() -> Rule:
    """Opening tax allocation reserves times the government borrowing rate."""
    return Product(
        accounts(2110, 2139, Measure.OPENING),
        Parameter(RATE),
        Quotient(YearMonths(), Constant(number(12))),
    )


def reserves(amount: int) -> Mapping[AccountNumber, Balance]:
    return {AccountNumber(2123): Balance(opening=kronor(amount), closing=Money(0))}


def x_rule() -> Rule:
    return Quotient(Sum(Field("x 22"), Field("x 55")), Field("x 1"))


RATES = (parameter(RATE, "0.0196", 2025), parameter(RATE, "0.0255", 2026))


# --- Scenarios ---


@dataclass
class Ctx:
    text: str = ""
    keys: list[FieldKey] = field(default_factory=lambda: [])
    end: date | None = None
    rule: Rule | None = None
    values: dict[FieldKey, Decimal] = field(default_factory=lambda: {})
    balances: Mapping[AccountNumber, Balance] = field(default_factory=lambda: {})
    stored: list[FieldDefinition] = field(default_factory=lambda: [])
    candidates: list[FieldDefinition] = field(default_factory=lambda: [])
    result: Decimal | list[FormError] | None = None
    errors: list[FormError] = field(default_factory=lambda: [])
    listed: list[FieldKey] = field(default_factory=lambda: [])


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@when(parsers.parse('nyckeln "{text}" tolkas'))
def _(ctx: Ctx, text: str) -> None:
    ctx.keys = [key(text)]


@when(parsers.parse('nycklarna "{first}" och "{second}" tolkas'))
def _(ctx: Ctx, first: str, second: str) -> None:
    ctx.keys = [key(first), key(second)]


@when(parsers.parse('beskattningsåret går ut "{end}"'))
def _(ctx: Ctx, end: str) -> None:
    ctx.end = date.fromisoformat(end)


@given(
    parsers.parse('en regel för "ink2 4.6a": ingående periodiseringsfonder gånger statslåneräntan')
)
def _(ctx: Ctx) -> None:
    ctx.rule = rate_rule()


@given(parsers.parse("ingående periodiseringsfonder på {amount:d} kr"))
def _(ctx: Ctx, amount: int) -> None:
    ctx.balances = reserves(amount)


@when(parsers.parse('regeln räknas för ett tolv månader långt beskattningsår som går ut "{end}"'))
def _(ctx: Ctx, end: str) -> None:
    assert ctx.rule is not None
    period = TaxPeriod.of(date.fromisoformat(end))
    inputs = Inputs(
        balances=ctx.balances,
        parameters=archive(parameters=RATES).parameters_for(period),
        year_months=12,
    )
    ctx.result = evaluate(ctx.rule, inputs)


@given(parsers.parse('att "ink2 1.16" är förnybar el i kWh till och med "{last}"'))
def _(ctx: Ctx, last: str) -> None:
    ctx.candidates.append(
        definition("ink2 1.16", None, valid_to=TaxPeriod.parse(last), unit=Unit.KWH)
    )


@given(parsers.parse('att "ink2 1.16" är gåvor i kr från "{first}"'))
def _(ctx: Ctx, first: str) -> None:
    ctx.candidates.append(definition("ink2 1.16", None, valid_from=TaxPeriod.parse(first)))


@given(parsers.parse('två definitioner av "ink2 1.16" som båda gäller "{period}"'))
def _(ctx: Ctx, period: str) -> None:
    both = TaxPeriod.parse(period)
    ctx.candidates = [
        definition("ink2 1.16", None, valid_to=both),
        definition("ink2 1.16", None, valid_from=both),
    ]


@when("definitionerna prövas")
def _(ctx: Ctx) -> None:
    for candidate in ctx.candidates:
        others = tuple(other for other in ctx.candidates if other is not candidate)
        ctx.errors += check(candidate, archive(*others))


@given('en regel för "ink2 4.6a" med ett räkneexempel där svaret är fel')
def _(ctx: Ctx) -> None:
    inputs = Inputs(balances=reserves(100000), parameters={RATE: Decimal("0.0196")})
    example = Example(inputs, number(2000))
    ctx.candidates = [definition("ink2 4.6a", rate_rule(), (example,), valid_to=2025)]
    ctx.stored = []


@given('en definition av "ink2 4.3c" utan källa')
def _(ctx: Ctx) -> None:
    ctx.candidates = [definition("ink2 4.3c", None, source="")]


@given('att "ink2 4.15" finns i blankettens index men inte är definierat')
def _(ctx: Ctx) -> None:
    assert key("ink2 4.15") in archive().gaps("ink2")


@given(parsers.parse('en definition av "{name}" som hämtar "{other}"'))
def _(ctx: Ctx, name: str, other: str) -> None:
    ctx.candidates = [fetch(name, other)]


@when("definitionen prövas")
def _(ctx: Ctx) -> None:
    (candidate,) = ctx.candidates
    rates = (parameter(RATE, "0.0196", 2025),)
    ctx.errors = check(candidate, archive(*ctx.stored, parameters=rates))


@given(parsers.parse('en regel för "x 43": summan av "x 22" och "x 55" delat på "x 1"'))
def _(ctx: Ctx) -> None:
    ctx.rule = x_rule()


@given(parsers.parse('att "x 22" är {a:d}, "x 55" är {b:d} och "x 1" är {c:d}'))
def _(ctx: Ctx, a: int, b: int, c: int) -> None:
    ctx.values = {key("x 22"): number(a), key("x 55"): number(b), key("x 1"): number(c)}


@given('att "x 1" är 0')
def _(ctx: Ctx) -> None:
    ctx.values = {key("x 22"): number(100), key("x 55"): number(200), key("x 1"): number(0)}


@when("regeln räknas")
def _(ctx: Ctx) -> None:
    assert ctx.rule is not None
    ctx.result = evaluate(ctx.rule, Inputs(fields=ctx.values))


@given(parsers.parse('att "{name}" bygger på "{other}"'))
def _(ctx: Ctx, name: str, other: str) -> None:
    ctx.stored.append(fetch(name, other))


@given(parsers.parse('att "{name}" hämtar "{other}"'))
def _(ctx: Ctx, name: str, other: str) -> None:
    ctx.stored.append(fetch(name, other))


@when(parsers.parse('fälten som bygger på "{name}" listas'))
def _(ctx: Ctx, name: str) -> None:
    ctx.listed = list(archive(*ctx.stored).dependents(key(name)))


@then(parsers.parse('är den "{expected}"'))
def _(ctx: Ctx, expected: str) -> None:
    (parsed,) = ctx.keys
    assert str(parsed) == expected


@then("är de olika fält")
def _(ctx: Ctx) -> None:
    first, second = ctx.keys
    assert first != second
    assert str(first) != str(second)


@then(parsers.parse('är perioden "{period}"'))
def _(ctx: Ctx, period: str) -> None:
    assert ctx.end is not None
    assert str(TaxPeriod.of(ctx.end)) == period


@then(parsers.parse("blir fältet {amount:d} kr"))
def _(ctx: Ctx, amount: int) -> None:
    assert ctx.result == number(amount)


@then("godkänns båda")
def _(ctx: Ctx) -> None:
    assert len(ctx.candidates) == 2
    assert ctx.errors == []


@then("godkänns den")
def _(ctx: Ctx) -> None:
    assert ctx.errors == []


@then(parsers.parse('blir felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    errors = ctx.result if isinstance(ctx.result, list) else ctx.errors
    assert codes(errors) == {FormErrorCode(code)}
    assert all(error.message for error in errors)


@then(parsers.parse('blir felet "{code}" med kärnans svar och exemplets svar'))
def _(ctx: Ctx, code: str) -> None:
    (error,) = ctx.errors
    assert error.code == FormErrorCode(code)
    assert error.computed == number(1960)
    assert error.expected == number(2000)
    assert error.message


@then(parsers.parse('"{name}" listas som en lucka'))
def _(ctx: Ctx, name: str) -> None:
    gaps = archive(*ctx.stored, *ctx.candidates).gaps("ink2")
    assert key(name) in gaps
    assert all(candidate.key not in gaps for candidate in ctx.candidates)


@then(parsers.parse('blir "x 43" {expected:d}'))
def _(ctx: Ctx, expected: int) -> None:
    assert ctx.result == number(expected)


@then(parsers.parse('regeln skrivs "{text}"'))
def _(ctx: Ctx, text: str) -> None:
    assert ctx.rule is not None
    assert describe(ctx.rule) == text


@then(parsers.parse('är de "{first}" och "{second}"'))
def _(ctx: Ctx, first: str, second: str) -> None:
    assert len(ctx.listed) == 2
    assert set(ctx.listed) == {key(first), key(second)}


# --- Invariants ---

field_keys = st.builds(
    FieldKey,
    st.sampled_from(["ink1", "ink2", "ink4", "ne", "k10"]),
    st.one_of(
        st.from_regex(r"[1-9][0-9]?\.[1-9][0-9]?[a-z]?", fullmatch=True),
        st.from_regex(r"r[1-9][0-9]?", fullmatch=True),
        st.sampled_from(["övriga-upplysningar", "uppdragstagare"]),
    ),
)
# Small enough that every intermediate result is exact.
amounts = st.integers(min_value=-(10**9), max_value=10**9)
ore = amounts.map(Money)


@for_all(field_keys)
def test_parse_and_str_are_each_others_inverse(original: FieldKey) -> None:
    assert FieldKey.parse(str(original)) == original
    assert FieldKey.parse(str(original).upper()) == original
    assert str(FieldKey.parse(str(original))) == str(original)


@for_all(st.dates(date(2000, 1, 1), date(2100, 12, 31)))
def test_every_end_date_belongs_to_exactly_one_period(end: date) -> None:
    intervals = {1: range(1, 5), 2: range(5, 7), 3: range(7, 9), 4: range(9, 13)}
    matching = [number for number, months in intervals.items() if end.month in months]
    period = TaxPeriod.of(end)
    assert [period.number] == matching
    assert period.year == end.year
    assert TaxPeriod.parse(str(period)) == period
    assert TaxPeriod.of(end + timedelta(days=1)) >= period


@for_all(st.dictionaries(st.sampled_from([2110, 2120, 2123, 2130, 2139]), ore), amounts)
def test_the_same_input_gives_the_same_result(balances: dict[int, Money], rate: int) -> None:
    def inputs(order: list[int]) -> Inputs:
        return Inputs(
            balances={AccountNumber(n): Balance(balances[n], Money(0)) for n in order},
            parameters={RATE: Decimal(rate).scaleb(-9)},
            year_months=12,
        )

    first = evaluate(rate_rule(), inputs(list(balances)))
    assert isinstance(first, Decimal), first
    assert first == evaluate(rate_rule(), inputs(list(balances)))
    assert first == evaluate(rate_rule(), inputs(list(reversed(balances))))


@for_all(amounts, amounts.filter(bool))
def test_the_calculation_is_exact(a: int, b: int) -> None:
    divided = Quotient(Constant(Decimal(a)), Constant(Decimal(b)))
    assert value_of(Product(divided, Constant(Decimal(b)))) == a


@for_all(st.lists(ore, min_size=1, max_size=5))
def test_only_the_finished_field_loses_its_ore(balances: list[Money]) -> None:
    books = {AccountNumber(1900 + n): Balance(Money(0), sek) for n, sek in enumerate(balances)}
    total = Decimal(sum(sek.ore for sek in balances)).scaleb(-2)
    result = value_of(accounts(1900, 1999), Inputs(balances=books))
    assert result == total.to_integral_value(rounding=ROUND_DOWN)


@for_all(st.lists(field_keys, min_size=2, max_size=6, unique=True))
def test_only_a_closed_chain_is_a_cycle(chain: list[FieldKey]) -> None:
    names = [str(item) for item in chain]
    codes_in_chain = {item.form for item in chain}
    forms = tuple(
        form(code, *(str(item) for item in chain if item.form == code)) for code in codes_in_chain
    )
    links = tuple(fetch(a, b) for a, b in pairwise(names))
    known = Archive(forms=forms, fields=links, parameters=())
    assert check(fetch(names[-1], "x 1"), replace(known, forms=(*forms, form("x", "x 1")))) == []
    assert codes(check(fetch(names[-1], names[0]), known)) == {FormErrorCode.CYCLE}
    closed = replace(known, fields=(*links, fetch(names[-1], names[0], previous_year=True)))
    assert set(closed.dependents(chain[-1])) >= set(chain[:-1])
    assert set(closed.dependencies(chain[0])) >= set(chain[1:])


# --- Rules from the spec without a scenario ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [("ink2 övriga-upplysningar", "ink2 övriga-upplysningar"), ("INK2R 2.1", "ink2 2.1")],
)
def test_a_field_without_a_number_has_a_name(text: str, expected: str) -> None:
    assert str(key(text)) == expected


@pytest.mark.parametrize("text", ["", "ink2", "   "])
def test_a_key_needs_both_a_form_and_a_field(text: str) -> None:
    with pytest.raises(ValueError):
        key(text)


@pytest.mark.parametrize("text", ["INK2 4.1 5", "INK2 4.3c 5", "NE R1 2"])
def test_a_number_after_a_numbered_field_is_not_a_key(text: str) -> None:
    with pytest.raises(ValueError):
        key(text)


def test_an_account_rule_reads_ranges_exceptions_and_the_chosen_balance() -> None:
    books = {
        AccountNumber(1910): Balance(kronor(10), kronor(15)),
        AccountNumber(1930): Balance(kronor(100), kronor(130)),
        AccountNumber(1940): Balance(kronor(1000), kronor(1100)),
        AccountNumber(2010): Balance(kronor(7), kronor(7)),
    }
    inputs = Inputs(balances=books)
    skipped = (AccountRange(AccountNumber(1940), AccountNumber(1949)),)
    for measure, expected in [
        (Measure.OPENING, 110),
        (Measure.CLOSING, 145),
        (Measure.CHANGE, 35),
    ]:
        assert value_of(accounts(1900, 1999, measure, skipped), inputs) == expected


def test_every_building_block_can_be_combined() -> None:
    inputs = Inputs(
        fields={key("x 1"): number(10)},
        previous={key("x 1"): number(4)},
        answers={"antal": number(3)},
        year_months=18,
    )
    difference = Difference(Field("x 1"), Field("x 1", previous_year=True))
    assert value_of(difference, inputs) == 6
    assert value_of(Product(Answer("antal"), YearMonths()), inputs) == 54
    assert value_of(Min(Answer("antal"), difference, YearMonths()), inputs) == 3
    assert value_of(Max(Answer("antal"), difference, YearMonths()), inputs) == 18


@pytest.mark.parametrize(
    ("comparison", "expected"),
    [
        (Comparison.LT, (1, 0, 0)),
        (Comparison.LE, (1, 1, 0)),
        (Comparison.EQ, (0, 1, 0)),
        (Comparison.GE, (0, 1, 1)),
        (Comparison.GT, (0, 0, 1)),
    ],
)
def test_when_chooses_by_comparison(comparison: Comparison, expected: tuple[int, ...]) -> None:
    one, zero = Constant(number(1)), Constant(number(0))
    results = tuple(
        value_of(When(Constant(number(left)), comparison, Constant(number(5)), one, zero))
        for left in (4, 5, 6)
    )
    assert results == expected


def test_when_keeps_a_division_by_zero_from_being_computed() -> None:
    zero = Constant(number(0))
    guarded = When(Field("x 1"), Comparison.EQ, zero, zero, x_rule())
    values = {key("x 22"): number(1), key("x 55"): number(2), key("x 1"): number(0)}
    assert value_of(guarded, Inputs(fields=values)) == 0
    hidden = Sum(Constant(number(1)), x_rule())
    assert codes(errors_of(hidden, Inputs(fields=values))) == {FormErrorCode.DIVISION_BY_ZERO}


@pytest.mark.parametrize(
    "rule",
    [
        Field("x 1"),
        Field("x 1", previous_year=True),
        Parameter(RATE),
        Answer("antal"),
        YearMonths(),
    ],
)
def test_a_missing_value_is_never_counted_as_zero(rule: Rule) -> None:
    errors = errors_of(Sum(Constant(number(1)), rule))
    assert codes(errors) == {FormErrorCode.MISSING_VALUE}


def test_only_an_example_without_months_counts_as_twelve() -> None:
    def checked(year_months: int | None, expected: int) -> set[FormErrorCode]:
        example = Example(Inputs(year_months=year_months), number(expected))
        return codes(check(definition("x 43", YearMonths(), (example,)), archive()))

    assert checked(None, 12) == set()
    assert checked(6, 6) == set()
    assert checked(6, 12) == {FormErrorCode.EXAMPLE_MISMATCH}


def test_a_field_that_builds_on_fields_counts_whole_kronor() -> None:
    inputs = Inputs(fields={key("x 1"): Decimal("1.90")})
    assert value_of(Product(Field("x 1"), Constant(number(10))), inputs) == 10


@pytest.mark.parametrize(("value", "expected"), [("1.99", 1), ("-1.99", -1), ("-0.50", 0)])
def test_the_ore_are_dropped_also_from_a_negative_field(value: str, expected: int) -> None:
    assert value_of(Constant(Decimal(value))) == expected


def test_parentheses_keep_the_order_of_calculation_apart() -> None:
    a, b, c = Field("x 1"), Field("x 22"), Field("x 55")
    assert describe(Difference(Difference(a, b), c)) != describe(Difference(a, Difference(b, c)))
    assert describe(Quotient(Quotient(a, b), c)) != describe(Quotient(a, Quotient(b, c)))
    assert describe(Product(Sum(a, b), c)) != describe(Sum(a, Product(b, c)))
    assert describe(Quotient(a, Sum(b, c))) == "x 1 / (x 22 + x 55)"


def balance_of(*numbers: int, excluding: tuple[int, ...] = ()) -> Accounts:
    def ranges(chosen: tuple[int, ...]) -> tuple[AccountRange, ...]:
        return tuple(AccountRange(AccountNumber(n), AccountNumber(n)) for n in chosen)

    return Accounts(ranges(numbers), ranges(excluding), Measure.CLOSING)


@pytest.mark.parametrize("operation", [Min, Max])
def test_a_list_of_accounts_is_not_read_as_more_operands(operation: type[Min | Max]) -> None:
    constant = Constant(number(1930))
    assert describe(operation(balance_of(1910, 1930))) != describe(
        operation(balance_of(1910), constant)
    )
    assert describe(operation(balance_of(1920, excluding=(1910, 1930)))) != describe(
        operation(balance_of(1920, excluding=(1910,)), constant)
    )


def test_a_parameter_is_not_read_as_a_field_or_an_answer() -> None:
    texts = {describe(rule) for rule in (Parameter("x 1"), Field("x 1"), Answer("x 1"))}
    assert len(texts) == 3
    assert describe(Parameter("svaret antal")) != describe(Answer("antal"))


def test_rules_with_the_same_text_give_the_same_result() -> None:
    """Every small rule is tried: one text never stands for two calculations."""
    atoms: list[Rule] = [
        balance_of(1910),
        balance_of(1910, 1930),
        balance_of(1910, 1920, excluding=(1920,)),
        balance_of(1910, 1920, excluding=(1920, 1930)),
        Constant(number(1930)),
        Constant(number(-7)),
        Field("x 1"),
    ]
    inputs = Inputs(
        fields={key("x 1"): number(104729)},
        balances={
            AccountNumber(1910): Balance(Money(0), kronor(7919)),
            AccountNumber(1920): Balance(Money(0), kronor(611953)),
            AccountNumber(1930): Balance(Money(0), kronor(-1299709)),
        },
    )

    def pairs(left: list[Rule], right: list[Rule]) -> list[Rule]:
        return [
            rule
            for a, b in product(left, right)
            for rule in (
                Sum(a, b),
                Difference(a, b),
                Product(a, b),
                Quotient(a, b),
                Min(a, b),
                Max(a, b),
                When(a, Comparison.LT, b, a, b),
            )
        ]

    small = pairs(atoms, atoms)
    triples: list[Rule] = [
        operation(a, b, c)
        for a, b, c in product(atoms, repeat=3)
        for operation in (Sum, Product, Min, Max)
    ]
    results: dict[str, Decimal | set[FormErrorCode]] = {}
    for rule in [*atoms, *small, *triples, *pairs(small, atoms), *pairs(atoms, small)]:
        outcome = evaluate(rule, inputs)
        result = codes(outcome) if isinstance(outcome, list) else outcome
        assert results.setdefault(describe(rule), result) == result, describe(rule)


@pytest.mark.parametrize(
    "rule",
    [Field("ink2 9.9"), Field("ne r1"), Sum(Constant(number(1)), Field("ink2 9.9"))],
)
def test_a_rule_cannot_point_outside_the_index(rule: Rule) -> None:
    values = {key("ink2 9.9"): number(1), key("ne r1"): number(1)}
    expected = value_of(rule, Inputs(fields=values))
    candidate = definition("ink2 1.1", rule, (Example(Inputs(fields=values), expected),))
    assert codes(check(candidate, archive())) == {FormErrorCode.UNKNOWN_FIELD}


@pytest.mark.parametrize("years", [(), (2025,), (2026,)])
def test_a_parameter_is_needed_for_every_period_the_field_applies(
    years: tuple[int, ...],
) -> None:
    inputs = Inputs(balances=reserves(100000), parameters={RATE: Decimal("0.0196")})
    candidate = definition(
        "ink2 4.6a", rate_rule(), (Example(inputs, number(1960)),), valid_to=2026
    )
    stored = tuple(rate for rate in RATES if rate.valid_from in years)
    assert codes(check(candidate, archive(parameters=stored))) == {FormErrorCode.UNKNOWN_PARAMETER}
    assert check(candidate, archive(parameters=RATES)) == []


RATE_2025 = parameter(RATE, "0.0196", 2025)
RATE_2026 = parameter(RATE, "0.0255", 2026)
OTHER_2025 = parameter(RATE, "0.03", 2025)
OTHER_2026 = parameter(RATE, "0.03", 2026)


def rate_field(valid_to: int) -> FieldDefinition:
    inputs = Inputs(balances=reserves(100000), parameters={RATE: Decimal("0.0196")})
    return definition("ink2 4.6a", rate_rule(), (Example(inputs, number(1960)),), valid_to=valid_to)


@pytest.mark.parametrize(
    ("valid_to", "parameters"),
    [
        (2025, (RATE_2025, OTHER_2025)),
        (2025, (OTHER_2025, RATE_2025)),
        (2026, (RATE_2025, RATE_2026, OTHER_2026)),
        (2026, (replace(RATE_2025, valid_to=TaxPeriod(2026, 1)), RATE_2026)),
    ],
)
def test_conflicting_parameter_values_are_not_chosen_between(
    valid_to: int, parameters: tuple[TaxParameter, ...]
) -> None:
    errors = check(rate_field(valid_to), archive(parameters=parameters))
    assert codes(errors) == {FormErrorCode.UNKNOWN_PARAMETER}


@pytest.mark.parametrize(
    "parameters",
    [(RATE_2025, RATE_2025), (RATE_2025, RATE_2026, OTHER_2026)],
    ids=["same value twice", "conflict outside the validity"],
)
def test_parameters_that_do_not_conflict_for_the_field_are_accepted(
    parameters: tuple[TaxParameter, ...],
) -> None:
    known = archive(parameters=parameters)
    assert check(rate_field(2025), known) == []
    assert known.parameters_for(TaxPeriod(2025, 4)) == {RATE: Decimal("0.0196")}


def test_conflicting_values_are_left_out_of_the_parameters_for_a_period() -> None:
    base_amount = parameter("prisbasbeloppet", "58800", 2025)
    known = archive(parameters=(RATE_2025, OTHER_2025, base_amount, RATE_2026))
    assert known.parameters_for(TaxPeriod(2025, 4)) == {"prisbasbeloppet": Decimal(58800)}
    assert known.parameters_for(TaxPeriod(2026, 1)) == {RATE: Decimal("0.0255")}


def test_a_ring_needs_a_period_that_all_its_definitions_share() -> None:
    back = replace(fetch("ink2 4.15", "ink2 1.1"), valid_from=2026)
    assert check(replace(fetch("ink2 1.1", "ink2 4.15"), valid_to=2025), archive(back)) == []
    overlapping = replace(fetch("ink2 1.1", "ink2 4.15"), valid_to=2026)
    assert codes(check(overlapping, archive(back))) == {FormErrorCode.CYCLE}


def test_a_longer_ring_is_no_cycle_when_two_of_its_links_never_meet() -> None:
    first = replace(fetch("ink2 4.15", "ink2 4.3c"), valid_to=2025)
    second = replace(fetch("ink2 4.3c", "ink2 1.1"), valid_from=2026)
    assert check(fetch("ink2 1.1", "ink2 4.15"), archive(first, second)) == []


def test_a_rule_that_computes_needs_an_example() -> None:
    candidate = definition("x 43", x_rule())
    assert codes(check(candidate, archive())) == {FormErrorCode.MISSING_EXAMPLE}


def test_a_blank_source_is_no_source() -> None:
    candidate = definition("ink2 4.3c", None, source="  ")
    assert codes(check(candidate, archive())) == {FormErrorCode.MISSING_SOURCE}


def test_a_field_may_build_on_its_own_value_from_last_year() -> None:
    assert check(fetch("ink2 1.1", "ink2 1.1", previous_year=True), archive()) == []


def test_dependencies_reach_every_level_and_other_forms() -> None:
    known = archive(fetch("ink2 1.1", "ink2 4.15"), fetch("ink2 4.15", "x 1"))
    assert set(known.dependencies(key("ink2 1.1"))) == {key("ink2 4.15"), key("x 1")}
    assert set(known.dependents(key("x 1"))) == {key("ink2 4.15"), key("ink2 1.1")}
    assert set(known.dependencies(key("x 1"))) == set()
