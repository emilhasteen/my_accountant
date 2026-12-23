"""What a form field is, and whether a new definition of one holds."""

from __future__ import annotations

import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import StrEnum

from my_accountant.ledger.company import CompanyForm

from .rules import (
    Field,
    FieldKey,
    FormError,
    FormErrorCode,
    Inputs,
    Parameter,
    Rule,
    evaluate,
    walk,
)


@dataclass(frozen=True, order=True, slots=True)
class TaxPeriod:
    """Skatteverket's period, after the month in which the tax year ends."""

    year: int
    number: int

    def __post_init__(self) -> None:
        if not 1 <= self.number <= 4:
            raise ValueError(f"a tax period is P1 to P4, not P{self.number}")

    @classmethod
    def of(cls, end: date) -> TaxPeriod:
        """The period of a tax year that ends on ``end``."""
        number = 1 if end.month <= 4 else 2 if end.month <= 6 else 3 if end.month <= 8 else 4
        return cls(end.year, number)

    @classmethod
    def parse(cls, text: str) -> TaxPeriod:
        year, separator, number = text.strip().upper().partition("P")
        if not separator:
            raise ValueError(f"not a tax period: {text!r}")
        return cls(int(year), int(number))

    def __str__(self) -> str:
        return f"{self.year}P{self.number}"


# Validity is compared as inclusive spans of consecutive period numbers.
_Span = tuple[int, int]
_FOREVER = sys.maxsize


def _span(valid_from: TaxPeriod | int, valid_to: TaxPeriod | int | None) -> _Span:
    """A year stands for all its periods; no end means until further notice."""

    def ordinal(period: TaxPeriod) -> int:
        return period.year * 4 + period.number - 1

    first = valid_from if isinstance(valid_from, TaxPeriod) else TaxPeriod(valid_from, 1)
    if valid_to is None:
        return ordinal(first), _FOREVER
    last = valid_to if isinstance(valid_to, TaxPeriod) else TaxPeriod(valid_to, 4)
    return ordinal(first), ordinal(last)


def _common(a: _Span, b: _Span) -> _Span | None:
    first, last = max(a[0], b[0]), min(a[1], b[1])
    return (first, last) if first <= last else None


def _period(ordinal: int) -> TaxPeriod:
    year, index = divmod(ordinal, 4)
    return TaxPeriod(year, index + 1)


def _covers(spans: Iterable[_Span], wanted: _Span) -> bool:
    next_uncovered = wanted[0]
    for first, last in sorted(spans):
        if first <= next_uncovered <= last:
            if last >= wanted[1]:
                return True
            next_uncovered = last + 1
    return False


class Unit(StrEnum):
    SEK = "SEK"
    KWH = "KWH"
    CHECK = "CHECK"


class Box(StrEnum):
    PLUS = "PLUS"
    MINUS = "MINUS"


@dataclass(frozen=True, slots=True)
class Example:
    inputs: Inputs
    expected: Decimal


@dataclass(frozen=True, slots=True)
class FieldDefinition:
    key: FieldKey
    label: str
    part: str
    unit: Unit
    boxes: frozenset[Box]
    valid_from: TaxPeriod | int
    valid_to: TaxPeriod | int | None
    guidance: str
    source: str
    rule: Rule | None
    preprinted: bool
    questions: tuple[str, ...]
    examples: tuple[Example, ...]
    sru: str | None

    def __post_init__(self) -> None:
        first, last = _span(self.valid_from, self.valid_to)
        if first > last:
            raise ValueError(f"{self.key}: validity ends before it starts")


@dataclass(frozen=True, slots=True)
class TaxParameter:
    name: str
    value: Decimal
    unit: str
    valid_from: TaxPeriod | int
    valid_to: TaxPeriod | int | None
    source: str

    def __post_init__(self) -> None:
        first, last = _span(self.valid_from, self.valid_to)
        if first > last:
            raise ValueError(f"{self.name}: validity ends before it starts")


@dataclass(frozen=True, slots=True)
class VerifiedPeriod:
    period: TaxPeriod
    source: str


@dataclass(frozen=True, slots=True)
class FormDefinition:
    code: str
    name: str
    company_forms: frozenset[CompanyForm]
    parts: tuple[str, ...]
    deadline_rules: tuple[str, ...]
    index: Mapping[FieldKey, str]
    verified_periods: tuple[VerifiedPeriod, ...]


def _referenced(rule: Rule, *, same_year_only: bool = False) -> tuple[FieldKey, ...]:
    return tuple(
        dict.fromkeys(
            node.key
            for node in walk(rule)
            if isinstance(node, Field) and not (same_year_only and node.previous_year)
        )
    )


def _reachable(start: FieldKey, edges: Mapping[FieldKey, list[FieldKey]]) -> tuple[FieldKey, ...]:
    found: dict[FieldKey, None] = {}
    queue = [start]
    for current in queue:
        for neighbour in edges.get(current, []):
            if neighbour != start and neighbour not in found:
                found[neighbour] = None
                queue.append(neighbour)
    return tuple(found)


@dataclass(frozen=True, slots=True)
class Archive:
    """The forms, field definitions and tax parameters known so far."""

    forms: tuple[FormDefinition, ...]
    fields: tuple[FieldDefinition, ...]
    parameters: tuple[TaxParameter, ...]

    def parameters_for(self, period: TaxPeriod) -> Mapping[str, Decimal]:
        """The values that apply in a period. Conflicting values are left out, not guessed."""
        wanted = _span(period, period)
        values: dict[str, set[Decimal]] = {}
        for p in self.parameters:
            if _common(_span(p.valid_from, p.valid_to), wanted):
                values.setdefault(p.name, set()).add(p.value)
        return {name: min(found) for name, found in values.items() if len(found) == 1}

    def gaps(self, form: str) -> tuple[FieldKey, ...]:
        """Fields in the form's index that nobody has defined yet."""
        matching = [f for f in self.forms if f.code == form]
        if not matching:
            raise KeyError(form)
        defined = {d.key for d in self.fields}
        return tuple(dict.fromkeys(k for f in matching for k in f.index if k not in defined))

    def has_in_index(self, key: FieldKey) -> bool:
        return any(f.code == key.form and key in f.index for f in self.forms)

    def dependencies(self, key: FieldKey) -> tuple[FieldKey, ...]:
        """Every field that ``key`` builds on, directly or indirectly, in any period."""
        edges: dict[FieldKey, list[FieldKey]] = {}
        for d in self.fields:
            if d.rule is not None:
                edges.setdefault(d.key, []).extend(_referenced(d.rule))
        return _reachable(key, edges)

    def dependents(self, key: FieldKey) -> tuple[FieldKey, ...]:
        """Every field that builds on ``key``, directly or indirectly, in any period."""
        edges: dict[FieldKey, list[FieldKey]] = {}
        for d in self.fields:
            if d.rule is not None:
                for other in _referenced(d.rule):
                    edges.setdefault(other, []).append(d.key)
        return _reachable(key, edges)


def _closes_a_cycle(definition: FieldDefinition, archive: Archive) -> bool:
    """Whether the definition leads back to itself within one year and one period."""
    if definition.rule is None:
        return False
    start = _span(definition.valid_from, definition.valid_to)
    queue = [(k, start) for k in _referenced(definition.rule, same_year_only=True)]
    seen = set(queue)
    for key, span in queue:
        if key == definition.key:
            return True
        for other in archive.fields:
            if other.key != key or other.rule is None:
                continue
            shared = _common(span, _span(other.valid_from, other.valid_to))
            if shared is None:
                continue
            for next_key in _referenced(other.rule, same_year_only=True):
                if (next_key, shared) not in seen:
                    seen.add((next_key, shared))
                    queue.append((next_key, shared))
    return False


def _first_conflict(parameters: Iterable[TaxParameter], wanted: _Span) -> TaxPeriod | None:
    """The first wanted period in which one parameter has two different values."""
    spans = [(_span(p.valid_from, p.valid_to), p.value) for p in parameters]
    clashes: list[int] = []
    for number, (span, value) in enumerate(spans):
        for other_span, other_value in spans[number + 1 :]:
            both = _common(span, other_span)
            if value == other_value or both is None:
                continue
            if clash := _common(both, wanted):
                clashes.append(clash[0])
    return _period(min(clashes)) if clashes else None


def _check_examples(definition: FieldDefinition, rule: Rule) -> list[FormError]:
    if not definition.examples:
        return [
            FormError(
                FormErrorCode.MISSING_EXAMPLE, f"{definition.key}: regeln saknar räkneexempel"
            )
        ]
    errors: list[FormError] = []
    for number, example in enumerate(definition.examples, start=1):
        inputs = example.inputs
        if inputs.year_months is None:
            # Only an example may leave the months out: it then shows a normal tax year.
            inputs = replace(inputs, year_months=12)
        result = evaluate(rule, inputs)
        if result == example.expected:
            continue
        if isinstance(result, Decimal):
            computed, answer = result, f"{result}"
        else:
            computed, answer = None, "; ".join(e.message for e in result)
        errors.append(
            FormError(
                FormErrorCode.EXAMPLE_MISMATCH,
                f"{definition.key}, räkneexempel {number}: kärnan får {answer}, "
                f"exemplet säger {example.expected}",
                computed=computed,
                expected=example.expected,
            )
        )
    return errors


def check(definition: FieldDefinition, archive: Archive) -> list[FormError]:
    """Every reason why the definition cannot be added to the archive."""
    key = definition.key
    span = _span(definition.valid_from, definition.valid_to)
    errors: list[FormError] = []

    def error(code: FormErrorCode, message: str) -> None:
        errors.append(FormError(code, f"{key}: {message}"))

    if not definition.source.strip():
        error(FormErrorCode.MISSING_SOURCE, "källa saknas")
    if any(
        other.key == key and _common(span, _span(other.valid_from, other.valid_to))
        for other in archive.fields
    ):
        error(FormErrorCode.OVERLAPPING_VALIDITY, "en annan definition gäller samma period")

    rule = definition.rule
    if rule is None:
        return errors
    for other in _referenced(rule):
        if not archive.has_in_index(other):
            error(FormErrorCode.UNKNOWN_FIELD, f"{other} finns inte i blankettens index")
    for name in dict.fromkeys(n.name for n in walk(rule) if isinstance(n, Parameter)):
        named = [p for p in archive.parameters if p.name == name]
        if not _covers((_span(p.valid_from, p.valid_to) for p in named), span):
            error(
                FormErrorCode.UNKNOWN_PARAMETER,
                f"parametern {name} saknas för en period då fältet gäller",
            )
        if clash := _first_conflict(named, span):
            error(
                FormErrorCode.UNKNOWN_PARAMETER,
                f"parametern {name} har värden som krockar från {clash}, inget väljs",
            )
    if _closes_a_cycle(definition, archive):
        error(FormErrorCode.CYCLE, "fältet beror på sig självt inom samma år")
    return errors + _check_examples(definition, rule)
