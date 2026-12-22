"""Acceptance and property tests for Money, bound to specs/karna/pengar.feature."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass, field
from decimal import ROUND_DOWN, Decimal

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.money import Money

scenarios("karna/pengar.feature")

amounts = st.integers(min_value=-(10**15), max_value=10**15).map(Money)
decimals = st.decimals(min_value=-(10**9), max_value=10**9, places=6)


@dataclass
class Ctx:
    text: str = ""
    decimal: Decimal = Decimal(0)
    terms: list[Money] = field(default_factory=lambda: [])
    result: Money = field(default_factory=lambda: Money(0))
    shown: str = ""
    error: Exception | None = None


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


# --- Scenarios ---


@given(parsers.parse('beloppet "{text}"'))
def _(ctx: Ctx, text: str) -> None:
    ctx.text = text


@when("det tolkas")
def _(ctx: Ctx) -> None:
    ctx.result = Money.parse(ctx.text)


@then(parsers.parse("är det {ore:d} öre"))
def _(ctx: Ctx, ore: int) -> None:
    assert ctx.result.ore == ore


@when("ett belopp skapas från flyttalet 0.1")
def _(ctx: Ctx) -> None:
    try:
        Money(0.1)  # type: ignore[arg-type]
    except TypeError as err:
        ctx.error = err


@then("avvisas det med ett typfel")
def _(ctx: Ctx) -> None:
    assert isinstance(ctx.error, TypeError)


@given(parsers.parse('{count:d} belopp på "{text}"'))
def _(ctx: Ctx, count: int, text: str) -> None:
    ctx.terms = [Money.parse(text)] * count


@when("de summeras")
def _(ctx: Ctx) -> None:
    ctx.result = sum(ctx.terms, Money(0))


@then(parsers.parse('är summan "{text}"'))
def _(ctx: Ctx, text: str) -> None:
    assert ctx.result == Money.parse(text)
    assert str(ctx.result) == text


@given(parsers.parse('decimaltalet "{text}"'))
def _(ctx: Ctx, text: str) -> None:
    ctx.decimal = Decimal(text.replace(",", "."))


@when("det görs om till ett belopp")
def _(ctx: Ctx) -> None:
    ctx.result = Money.from_decimal(ctx.decimal)


@given(parsers.parse("beloppet {ore:d} öre"))
def _(ctx: Ctx, ore: int) -> None:
    ctx.result = Money(ore)


@when("det visas")
def _(ctx: Ctx) -> None:
    ctx.shown = str(ctx.result)


@then(parsers.parse('står det "{text}"'))
def _(ctx: Ctx, text: str) -> None:
    assert ctx.shown == text


# --- Invariants ---


@for_all(amounts, amounts, amounts)
def test_addition_is_associative(a: Money, b: Money, c: Money) -> None:
    assert (a + b) + c == a + (b + c)


@for_all(amounts, amounts)
def test_addition_is_commutative(a: Money, b: Money) -> None:
    assert a + b == b + a


@for_all(amounts)
def test_adding_the_negation_gives_zero(a: Money) -> None:
    assert a + (-a) == Money(0)


@for_all(amounts, amounts)
def test_subtraction_adds_the_negation(a: Money, b: Money) -> None:
    assert a - b == a + (-b)


@for_all(amounts, amounts)
def test_order_follows_ore(a: Money, b: Money) -> None:
    assert (a < b) == (a.ore < b.ore)


@for_all(decimals)
def test_rounding_gives_the_nearest_whole_ore(value: Decimal) -> None:
    ore = Money.from_decimal(value).ore
    assert type(ore) is int
    assert abs(value * 100 - ore) <= Decimal("0.5")


@for_all(amounts)
def test_shown_amount_parses_back(a: Money) -> None:
    assert Money.parse(str(a)) == a


# --- Interface details from the spec ---


def test_half_ore_rounds_away_from_zero_for_negative_amounts() -> None:
    assert Money.from_decimal(Decimal("-0.005")) == Money(-1)


def test_rounding_rule_is_a_named_argument() -> None:
    assert Money.from_decimal(Decimal("0.005"), rounding=ROUND_DOWN) == Money(0)


def test_from_decimal_rejects_float() -> None:
    with pytest.raises(TypeError):
        Money.from_decimal(0.1)  # type: ignore[arg-type]


def test_money_is_immutable() -> None:
    with pytest.raises(FrozenInstanceError):
        Money(1).ore = 2  # type: ignore[misc]


@pytest.mark.parametrize("text", ["", "abc", "12,505", "1,2,3"])
def test_unreadable_amounts_are_rejected(text: str) -> None:
    with pytest.raises(ValueError):
        Money.parse(text)


def test_negative_amount_is_shown_with_a_minus_sign() -> None:
    assert str(Money(-123450)) == "-1 234,50"
    assert str(Money(-5)) == "-0,05"
