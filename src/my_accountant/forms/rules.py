"""Calculation rules of a form field: building blocks, evaluation and description.

A rule is data, never code or free text. Calculation is exact (``Fraction``); only the
finished field is cut to a whole number by dropping the decimals. Account balances keep
the sign they have in ``Inputs``.
"""

from __future__ import annotations

import math
import operator
import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from fractions import Fraction

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money

# The parts INK2R and INK2S (and so on) share the prefix of their form.
_FORM_PART = re.compile(r"(ink\d)[rs]")


@dataclass(frozen=True, slots=True)
class FieldKey:
    """The unique name of a field: form and field, for example ``ink2 1.6a``."""

    form: str
    field: str

    def __post_init__(self) -> None:
        form = unicodedata.normalize("NFC", self.form).lower().strip()
        words = unicodedata.normalize("NFC", self.field).lower().split()
        if not form or not words:
            raise ValueError("a field key needs both a form and a field")
        if part := _FORM_PART.fullmatch(form):
            form = part.group(1)
        # "1.6 a" is the point 1.6a; a field without a number has a hyphenated name.
        lettered = (
            len(words) == 2 and words[0][-1].isdigit() and len(words[1]) == 1 and words[1].isalpha()
        )
        # Joining a number to a numbered field would name another, real field.
        numbered = any(c.isdigit() for c in words[0])
        if numbered and any(word[0].isdigit() for word in words[1:]):
            raise ValueError(f"not a field: {self.field!r} has a number after a numbered field")
        object.__setattr__(self, "form", form)
        object.__setattr__(self, "field", ("" if lettered else "-").join(words))

    @classmethod
    def parse(cls, text: str) -> FieldKey:
        form, _, rest = text.strip().partition(" ")
        return cls(form, rest)

    def __str__(self) -> str:
        return f"{self.form} {self.field}"


class FormErrorCode(StrEnum):
    MISSING_SOURCE = "MISSING_SOURCE"
    UNKNOWN_FIELD = "UNKNOWN_FIELD"
    UNKNOWN_PARAMETER = "UNKNOWN_PARAMETER"
    CYCLE = "CYCLE"
    OVERLAPPING_VALIDITY = "OVERLAPPING_VALIDITY"
    MISSING_EXAMPLE = "MISSING_EXAMPLE"
    EXAMPLE_MISMATCH = "EXAMPLE_MISMATCH"
    DIVISION_BY_ZERO = "DIVISION_BY_ZERO"
    MISSING_VALUE = "MISSING_VALUE"


@dataclass(frozen=True, slots=True)
class FormError:
    code: FormErrorCode
    message: str
    computed: Decimal | None = None
    expected: Decimal | None = None


class Measure(StrEnum):
    OPENING = "OPENING"
    CLOSING = "CLOSING"
    CHANGE = "CHANGE"


class Comparison(StrEnum):
    LT = "<"
    LE = "<="
    EQ = "="
    GE = ">="
    GT = ">"


@dataclass(frozen=True, slots=True)
class AccountRange:
    """An inclusive range of account numbers."""

    first: AccountNumber
    last: AccountNumber

    def __post_init__(self) -> None:
        if self.first.value > self.last.value:
            raise ValueError("an account range cannot end before it starts")

    def __contains__(self, account: AccountNumber) -> bool:
        return self.first.value <= account.value <= self.last.value


@dataclass(frozen=True, slots=True)
class Balance:
    opening: Money
    closing: Money


@dataclass(frozen=True, slots=True)
class Accounts:
    ranges: tuple[AccountRange, ...]
    excluding: tuple[AccountRange, ...]
    measure: Measure

    def covers(self, account: AccountNumber) -> bool:
        return any(account in r for r in self.ranges) and not any(
            account in r for r in self.excluding
        )


@dataclass(frozen=True, slots=True, init=False)
class Field:
    """The value of another field, possibly on another form or from last year."""

    key: FieldKey
    previous_year: bool

    def __init__(self, key: FieldKey | str, previous_year: bool = False) -> None:
        parsed = FieldKey.parse(key) if isinstance(key, str) else key
        object.__setattr__(self, "key", parsed)
        object.__setattr__(self, "previous_year", previous_year)


@dataclass(frozen=True, slots=True)
class Parameter:
    name: str


@dataclass(frozen=True, slots=True)
class Answer:
    name: str


@dataclass(frozen=True, slots=True)
class YearMonths:
    """The number of months in the tax year."""


@dataclass(frozen=True, slots=True)
class Constant:
    value: Decimal


def _operands(operands: tuple[Rule, ...]) -> tuple[Rule, ...]:
    if not operands:
        raise ValueError("an operation needs at least one operand")
    return operands


@dataclass(frozen=True, slots=True, init=False)
class Sum:
    operands: tuple[Rule, ...]

    def __init__(self, *operands: Rule) -> None:
        object.__setattr__(self, "operands", _operands(operands))


@dataclass(frozen=True, slots=True, init=False)
class Product:
    operands: tuple[Rule, ...]

    def __init__(self, *operands: Rule) -> None:
        object.__setattr__(self, "operands", _operands(operands))


@dataclass(frozen=True, slots=True, init=False)
class Min:
    operands: tuple[Rule, ...]

    def __init__(self, *operands: Rule) -> None:
        object.__setattr__(self, "operands", _operands(operands))


@dataclass(frozen=True, slots=True, init=False)
class Max:
    operands: tuple[Rule, ...]

    def __init__(self, *operands: Rule) -> None:
        object.__setattr__(self, "operands", _operands(operands))


@dataclass(frozen=True, slots=True)
class Difference:
    left: Rule
    right: Rule


@dataclass(frozen=True, slots=True)
class Quotient:
    left: Rule
    right: Rule


@dataclass(frozen=True, slots=True)
class When:
    """``then`` if ``left comparison right`` holds, else ``otherwise``."""

    left: Rule
    comparison: Comparison
    right: Rule
    then: Rule
    otherwise: Rule


Rule = (
    Accounts
    | Field
    | Parameter
    | Answer
    | YearMonths
    | Constant
    | Sum
    | Difference
    | Product
    | Quotient
    | Min
    | Max
    | When
)


# The finished value of a field: a whole number of the field's unit.
FieldValue = Decimal


@dataclass(frozen=True, slots=True)
class Inputs:
    """Everything a rule may read. Accounts that are absent have no balance."""

    fields: Mapping[FieldKey, Decimal] = field(default_factory=lambda: {})
    previous: Mapping[FieldKey, Decimal] = field(default_factory=lambda: {})
    balances: Mapping[AccountNumber, Balance] = field(default_factory=lambda: {})
    parameters: Mapping[str, Decimal] = field(default_factory=lambda: {})
    answers: Mapping[str, Decimal] = field(default_factory=lambda: {})
    # Never assumed: a short or extended tax year would silently give the wrong amount.
    year_months: int | None = None


def walk(rule: Rule) -> Iterator[Rule]:
    """The rule and every rule inside it, including both branches of ``When``."""
    yield rule
    match rule:
        case Sum() | Product() | Min() | Max():
            children = rule.operands
        case Difference() | Quotient():
            children = (rule.left, rule.right)
        case When():
            children = (rule.left, rule.right, rule.then, rule.otherwise)
        case _:
            children = ()
    for child in children:
        yield from walk(child)


class _Failed(Exception):
    def __init__(self, errors: list[FormError]) -> None:
        super().__init__(errors)
        self.errors = errors


def _fail(code: FormErrorCode, message: str) -> _Failed:
    return _Failed([FormError(code, message)])


def _missing(rule: Rule) -> _Failed:
    return _fail(FormErrorCode.MISSING_VALUE, f"Värde saknas: {describe(rule)}")


def _all_values(rules: tuple[Rule, ...], inputs: Inputs) -> list[Fraction]:
    """Evaluate every operand, so that all their errors are reported at once."""
    values: list[Fraction] = []
    errors: list[FormError] = []
    for rule in rules:
        try:
            values.append(_value(rule, inputs))
        except _Failed as failed:
            errors += failed.errors
    if errors:
        raise _Failed(errors)
    return values


_COMPARE: Mapping[Comparison, Callable[[Fraction, Fraction], bool]] = {
    Comparison.LT: operator.lt,
    Comparison.LE: operator.le,
    Comparison.EQ: operator.eq,
    Comparison.GE: operator.ge,
    Comparison.GT: operator.gt,
}


def _balance(rule: Accounts, inputs: Inputs) -> Fraction:
    ore = 0
    for account, balance in inputs.balances.items():
        if not rule.covers(account):
            continue
        match rule.measure:
            case Measure.OPENING:
                ore += balance.opening.ore
            case Measure.CLOSING:
                ore += balance.closing.ore
            case Measure.CHANGE:
                ore += balance.closing.ore - balance.opening.ore
    return Fraction(ore, 100)


def _value(rule: Rule, inputs: Inputs) -> Fraction:
    match rule:
        case Accounts():
            return _balance(rule, inputs)
        case Field():
            values = inputs.previous if rule.previous_year else inputs.fields
            if rule.key not in values:
                raise _missing(rule)
            # A field that builds on a field counts with the finished whole number.
            return Fraction(math.trunc(values[rule.key]))
        case Parameter():
            if rule.name not in inputs.parameters:
                raise _missing(rule)
            return Fraction(inputs.parameters[rule.name])
        case Answer():
            if rule.name not in inputs.answers:
                raise _missing(rule)
            return Fraction(inputs.answers[rule.name])
        case YearMonths():
            if inputs.year_months is None:
                raise _missing(rule)
            return Fraction(inputs.year_months)
        case Constant():
            return Fraction(rule.value)
        case Sum():
            return sum(_all_values(rule.operands, inputs), Fraction())
        case Product():
            return math.prod(_all_values(rule.operands, inputs), start=Fraction(1))
        case Min():
            return min(_all_values(rule.operands, inputs))
        case Max():
            return max(_all_values(rule.operands, inputs))
        case Difference():
            left, right = _all_values((rule.left, rule.right), inputs)
            return left - right
        case Quotient():
            left, right = _all_values((rule.left, rule.right), inputs)
            if right == 0:
                raise _fail(FormErrorCode.DIVISION_BY_ZERO, f"Division med noll: {describe(rule)}")
            return left / right
        case When():
            left, right = _all_values((rule.left, rule.right), inputs)
            chosen = rule.then if _COMPARE[rule.comparison](left, right) else rule.otherwise
            return _value(chosen, inputs)


def evaluate(rule: Rule, inputs: Inputs) -> FieldValue | list[FormError]:
    """The whole number of the field's unit that the rule gives, or why it gives none."""
    try:
        return FieldValue(math.trunc(_value(rule, inputs)))
    except _Failed as failed:
        return failed.errors


_MEASURE_TEXT = {
    Measure.OPENING: "ingående saldo",
    Measure.CLOSING: "utgående saldo",
    Measure.CHANGE: "årets förändring",
}

# How tightly an operation binds; an operand that binds less gets parentheses.
_CHOICE, _ADDITIVE, _MULTIPLICATIVE, _ATOM = range(4)


def _ranges(ranges: tuple[AccountRange, ...]) -> str:
    text = ", ".join(
        str(r.first.value) if r.first == r.last else f"{r.first.value}–{r.last.value}"
        for r in ranges
    )
    # Without parentheses the list would run into the next operand of min and max.
    return f"({text})" if len(ranges) > 1 else text


def _binding(rule: Rule) -> int:
    match rule:
        case When():
            return _CHOICE
        case Sum() | Difference():
            return _ADDITIVE
        case Product() | Quotient():
            return _MULTIPLICATIVE
        case _:
            return _ATOM


def _chain(operands: tuple[Rule, ...], sign: str, binding: int) -> str:
    """Read from the left, so a later operand of equal binding needs parentheses."""
    return f" {sign} ".join(
        _enclose(operand, binding if position == 0 else binding + 1)
        for position, operand in enumerate(operands)
    )


def _enclose(rule: Rule, minimum: int) -> str:
    text = describe(rule)
    return f"({text})" if _binding(rule) < minimum else text


def describe(rule: Rule) -> str:
    """The rule in Swedish plain text, with the order of calculation made explicit."""
    match rule:
        case Accounts():
            text = f"{_MEASURE_TEXT[rule.measure]} {_ranges(rule.ranges)}"
            return f"{text} utom {_ranges(rule.excluding)}" if rule.excluding else text
        case Field():
            return f"förra årets {rule.key}" if rule.previous_year else str(rule.key)
        case Parameter():
            return f"parametern {rule.name}"
        case Answer():
            return f"svaret {rule.name}"
        case YearMonths():
            return "månader i beskattningsåret"
        case Constant():
            text = f"{rule.value:f}"
            return f"({text})" if rule.value < 0 else text
        case Sum():
            return _chain(rule.operands, "+", _ADDITIVE)
        case Difference():
            return _chain((rule.left, rule.right), "-", _ADDITIVE)
        case Product():
            return _chain(rule.operands, "*", _MULTIPLICATIVE)
        case Quotient():
            return _chain((rule.left, rule.right), "/", _MULTIPLICATIVE)
        case Min():
            return f"min({', '.join(map(describe, rule.operands))})"
        case Max():
            return f"max({', '.join(map(describe, rule.operands))})"
        case When():
            left, right, then, otherwise = (
                _enclose(part, _ADDITIVE)
                for part in (rule.left, rule.right, rule.then, rule.otherwise)
            )
            return f"om {left} {rule.comparison} {right}: {then}, annars {otherwise}"
