"""Fill in a form from the books, the archive and the answers: pure, exact and traceable.

A field that lacks something has a status instead of a value. Nothing is read as zero.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from enum import StrEnum
from graphlib import CycleError, TopologicalSorter

from my_accountant.ledger.accounts import AccountClass, AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear

from .definition import (
    Archive,
    Box,
    FieldDefinition,
    FormDefinition,
    TaxParameter,
    TaxPeriod,
    Unit,
)
from .rules import (
    Accounts,
    Answer,
    Balance,
    Difference,
    Field,
    FieldKey,
    FormErrorCode,
    Inputs,
    Measure,
    Parameter,
    Rule,
    YearMonths,
    describe,
    evaluate,
    walk,
)

# The parts of a form that are the balance sheet and the income statement.
_STATEMENT_PARTS = frozenset({"INK2R", "NE"})
_BALANCE_SHEET_PART = "INK2R"


class FieldStatus(StrEnum):
    COMPUTED = "COMPUTED"
    ANSWERED = "ANSWERED"
    PREPRINTED = "PREPRINTED"  # to be compared with what Skatteverket has printed
    EMPTY = "EMPTY"
    NEEDS_ANSWER = "NEEDS_ANSWER"
    NOT_DEFINED = "NOT_DEFINED"


class ProblemCode(StrEnum):
    UNMAPPED_ACCOUNT = "UNMAPPED_ACCOUNT"
    ACCOUNT_USED_TWICE = "ACCOUNT_USED_TWICE"
    DIVISION_BY_ZERO = "DIVISION_BY_ZERO"
    CYCLE = "CYCLE"


class FillErrorCode(StrEnum):
    UNKNOWN_FORM = "UNKNOWN_FORM"
    NOT_VERIFIED = "NOT_VERIFIED"


class FillError(ValueError):
    """Why the form cannot be filled in at all. The message is in Swedish."""

    def __init__(self, code: FillErrorCode, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Problem:
    code: ProblemCode
    message: str
    account: AccountNumber | None = None
    keys: tuple[FieldKey, ...] = ()


@dataclass(frozen=True, slots=True)
class Trace:
    """Where an amount comes from."""

    accounts: Mapping[AccountNumber, Balance]
    fields: Mapping[FieldKey, Decimal]
    previous: Mapping[FieldKey, Decimal]
    parameters: tuple[TaxParameter, ...]
    answers: Mapping[str, Decimal]
    year_months: int | None
    source: str


@dataclass(frozen=True, slots=True)
class FilledField:
    key: FieldKey
    definition: FieldDefinition | None
    plus: Money | Decimal | None
    minus: Money | Decimal | None
    value: Decimal | None  # what other fields count with
    status: FieldStatus
    trace: Trace


@dataclass(frozen=True, slots=True)
class MissingItem:
    """A field that lacks something of its own, not only what another field lacks."""

    key: FieldKey
    status: FieldStatus
    needs: tuple[str, ...]
    questions: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FilledForm:
    form: FormDefinition
    year: FinancialYear
    period: TaxPeriod
    fields: Mapping[FieldKey, FilledField]
    missing: tuple[MissingItem, ...]
    problems: tuple[Problem, ...]
    balance_difference: Money | None


def fill(
    form: str,
    year: FinancialYear,
    balances: Mapping[AccountNumber, Balance],
    answers: Mapping[str, Decimal],
    previous: Sequence[FilledForm],
    archive: Archive,
) -> FilledForm:
    """Fill in ``form`` for ``year``. ``previous`` holds last year's form and, for the
    same year, the other forms that this one reads."""
    period = TaxPeriod.of(year.end)
    definition = _form_definition(archive, form, period)
    last_end = year.start - timedelta(days=1)
    sources = _Sources(
        form=definition.code,
        balances=dict(sorted(balances.items(), key=lambda item: item[0].value)),
        answers=answers,
        parameters=_parameters(archive, period),
        year_months=len(year.periods()),
        same_year=tuple(
            f for f in previous if (f.year.start, f.year.end) == (year.start, year.end)
        ),
        last_year=tuple(f for f in previous if f.year.end == last_end),
    )
    definitions = {d.key: d for d in archive.fields if _applies(d, period)}
    order, rings = _order(_dependencies(definition, definitions))

    problems = [_cycle_problem(ring) for ring in rings]
    in_ring = {key for ring in rings for key in ring}
    done: dict[FieldKey, FilledField] = {}
    needs: dict[FieldKey, tuple[str, ...]] = {}  # only the fields that are a root
    for key in order:
        found = definitions.get(key)
        if found is None or key in in_ring:
            done[key] = _without_value(key, found, FieldStatus.NOT_DEFINED)
            needs[key] = ()
            continue
        result = _fill_field(found, sources, done)
        done[key] = result.field
        if result.needs is not None:
            needs[key] = result.needs
        if result.division_by_zero:
            message = f"{key}: division med noll"
            problems.append(Problem(ProblemCode.DIVISION_BY_ZERO, message, keys=(key,)))

    fields = {key: done[key] for key in definition.index}
    parts = {*definition.parts, *(f.definition.part for f in fields.values() if f.definition)}
    if _STATEMENT_PARTS.intersection(parts):
        problems += _account_problems(fields, sources.balances)
    missing = tuple(
        MissingItem(
            key,
            field.status,
            needs[key],
            field.definition.questions if field.definition else (),
        )
        for key, field in fields.items()
        if key in needs
    )
    return FilledForm(
        definition,
        year,
        period,
        fields,
        missing,
        tuple(problems),
        None if _hides_a_balance(fields, problems) else _balance_difference(fields),
    )


# --- What applies in the period ---


def _form_definition(archive: Archive, code: str, period: TaxPeriod) -> FormDefinition:
    matching = [f for f in archive.forms if f.code == code]
    if not matching:
        raise FillError(FillErrorCode.UNKNOWN_FORM, f"blanketten {code} finns inte i arkivet")
    for form in matching:
        if any(verified.period == period for verified in form.verified_periods):
            return form
    raise FillError(FillErrorCode.NOT_VERIFIED, f"{code} är inte kontrollerad för {period}")


def _applies(item: FieldDefinition | TaxParameter, period: TaxPeriod) -> bool:
    """A year as limit stands for all its periods; no end means until further notice."""
    first, last = item.valid_from, item.valid_to
    if isinstance(first, int):
        first = TaxPeriod(first, 1)
    if isinstance(last, int):
        last = TaxPeriod(last, 4)
    return first <= period and (last is None or period <= last)


def _parameters(archive: Archive, period: TaxPeriod) -> Mapping[str, TaxParameter]:
    """The parameters of the period. The archive leaves out those with conflicting values."""
    values = archive.parameters_for(period)
    return {
        p.name: p for p in reversed(archive.parameters) if p.name in values and _applies(p, period)
    }


# --- The order of calculation ---


def _dependencies(
    form: FormDefinition, definitions: Mapping[FieldKey, FieldDefinition]
) -> dict[FieldKey, tuple[FieldKey, ...]]:
    """For every field to calculate, the fields of the same form and year that it reads."""
    edges: dict[FieldKey, tuple[FieldKey, ...]] = {}
    queue = list(form.index)
    for key in queue:
        if key in edges:
            continue
        found = definitions.get(key)
        edges[key] = (
            tuple(
                node.key
                for node in walk(found.rule)
                if isinstance(node, Field) and not node.previous_year and node.key.form == form.code
            )
            if found and found.rule is not None
            else ()
        )
        queue += edges[key]
    return edges


def _order(
    edges: dict[FieldKey, tuple[FieldKey, ...]],
) -> tuple[list[FieldKey], list[tuple[FieldKey, ...]]]:
    """The fields with dependencies first, and the rings that had to be cut to get there."""
    remaining = dict(edges)
    rings: list[tuple[FieldKey, ...]] = []
    while True:
        try:
            return list(TopologicalSorter(remaining).static_order()), rings
        except CycleError as error:
            cycle: list[FieldKey] = error.args[1]
            ring = tuple(sorted(set(cycle), key=str))
            rings.append(ring)
            remaining.update(dict.fromkeys(ring, ()))


def _cycle_problem(ring: tuple[FieldKey, ...]) -> Problem:
    message = f"fälten beror på varandra i en ring: {', '.join(map(str, ring))}"
    return Problem(ProblemCode.CYCLE, message, keys=ring)


# --- One field ---


@dataclass(frozen=True, slots=True)
class _Sources:
    """What every field of one form is calculated from."""

    form: str
    balances: Mapping[AccountNumber, Balance]
    answers: Mapping[str, Decimal]
    parameters: Mapping[str, TaxParameter]
    year_months: int
    same_year: tuple[FilledForm, ...]
    last_year: tuple[FilledForm, ...]

    def elsewhere(self, node: Field) -> FilledField | None:
        """A field of another form or of last year. Of two that disagree neither is chosen."""
        forms = self.last_year if node.previous_year else self.same_year
        found = [f.fields[node.key] for f in forms if node.key in f.fields]
        return found[0] if len({f.value for f in found}) == 1 else None


@dataclass(frozen=True, slots=True)
class _Result:
    field: FilledField
    needs: tuple[str, ...] | None = None  # None unless the field is a root of what is missing
    division_by_zero: bool = False


def _without_value(
    key: FieldKey,
    definition: FieldDefinition | None,
    status: FieldStatus,
    trace: Trace | None = None,
) -> FilledField:
    if trace is None:
        source = definition.source if definition else ""
        trace = Trace({}, {}, {}, (), {}, None, source)
    return FilledField(key, definition, None, None, None, status, trace)


def _fill_field(
    definition: FieldDefinition, sources: _Sources, done: Mapping[FieldKey, FilledField]
) -> _Result:
    if not definition.boxes:
        # An amount without a box would be lost on the form but still count in other fields.
        nowhere = _without_value(definition.key, definition, FieldStatus.NOT_DEFINED)
        return _Result(nowhere, ("rutor",))
    # A field without a rule is answered under its own key.
    rule = definition.rule if definition.rule is not None else Answer(str(definition.key))
    nodes = tuple(walk(rule))
    fields: dict[FieldKey, Decimal] = {}
    previous: dict[FieldKey, Decimal] = {}
    previous_answered: dict[FieldKey, Decimal] = {}
    answers = {
        n.name: sources.answers[n.name]
        for n in nodes
        if isinstance(n, Answer) and n.name in sources.answers
    }
    lacking: list[FieldStatus] = []
    needs: list[str] = []

    for node in nodes:
        if not isinstance(node, Field):
            continue
        own = not node.previous_year and node.key.form == sources.form
        found = done[node.key] if own else sources.elsewhere(node)
        values = previous if node.previous_year else fields
        if found is not None and found.value is not None:
            values[node.key] = found.value
        elif own:
            lacking.append(done[node.key].status)
        elif node.previous_year and (name := describe(node)) in sources.answers:
            previous_answered[node.key] = answers[name] = sources.answers[name]
        elif found is not None:
            lacking.append(found.status)
            needs.append(_name(node))

    inputs = Inputs(
        fields=fields,
        previous={**previous, **previous_answered},
        balances=sources.balances,
        parameters={name: p.value for name, p in sources.parameters.items()},
        answers=sources.answers,
        year_months=sources.year_months,
    )
    result = evaluate(rule, inputs)
    division_by_zero = False
    if isinstance(result, list):
        errors = set(result)
        division_by_zero = any(e.code == FormErrorCode.DIVISION_BY_ZERO for e in errors)
        if division_by_zero:
            lacking.append(FieldStatus.NEEDS_ANSWER)
        for node in nodes:
            if not isinstance(node, Answer | Parameter | Field):
                continue
            if isinstance(node, Field) and not node.previous_year and node.key.form == sources.form:
                continue  # that field is the root, not this one
            alone = evaluate(node, inputs)
            if isinstance(alone, list) and errors.issuperset(alone):
                needs.append(_name(node))
                lacking.append(
                    FieldStatus.NOT_DEFINED
                    if isinstance(node, Parameter)
                    else FieldStatus.NEEDS_ANSWER
                )

    trace = Trace(
        accounts=_accounts_read(nodes, sources.balances),
        fields=fields,
        previous=previous,
        parameters=tuple(
            dict.fromkeys(
                sources.parameters[n.name]
                for n in nodes
                if isinstance(n, Parameter) and n.name in sources.parameters
            )
        ),
        answers=answers,
        year_months=sources.year_months if any(isinstance(n, YearMonths) for n in nodes) else None,
        source=definition.source,
    )
    if lacking or isinstance(result, list):
        status = (
            FieldStatus.NOT_DEFINED
            if FieldStatus.NOT_DEFINED in lacking
            else FieldStatus.NEEDS_ANSWER
        )
        is_root = bool(needs) or division_by_zero
        return _Result(
            _without_value(definition.key, definition, status, trace),
            tuple(dict.fromkeys(needs)) if is_root else None,
            division_by_zero,
        )
    return _Result(_with_value(definition, result, inputs, trace))


def _name(node: Answer | Parameter | Field) -> str:
    """What is needed, as it is named where it can be supplied."""
    match node:
        case Answer() | Parameter():
            return node.name
        case Field():
            return describe(node) if node.previous_year else str(node.key)


def _accounts_read(
    nodes: tuple[Rule, ...], balances: Mapping[AccountNumber, Balance]
) -> Mapping[AccountNumber, Balance]:
    rules = [n for n in nodes if isinstance(n, Accounts)]
    return {
        account: balance
        for account, balance in balances.items()
        if any(r.covers(account) and _has_balance(balance, r.measure) for r in rules)
    }


def _has_balance(balance: Balance, measure: Measure) -> bool:
    opening, closing = balance.opening.ore != 0, balance.closing.ore != 0
    match measure:
        case Measure.OPENING:
            return opening
        case Measure.CLOSING:
            return closing
        case Measure.CHANGE:
            return opening or closing


def _with_value(
    definition: FieldDefinition, value: Decimal, inputs: Inputs, trace: Trace
) -> FilledField:
    two_boxes = definition.boxes >= {Box.PLUS, Box.MINUS}
    if two_boxes and isinstance(definition.rule, Difference):
        # Each side has its own box, cut by itself. A negative side belongs in the other.
        left = _whole(definition.rule.left, inputs)
        right = _whole(definition.rule.right, inputs)
        value = left - right
        plus = max(left, Decimal(0)) + max(-right, Decimal(0))
        minus = max(right, Decimal(0)) + max(-left, Decimal(0))
    elif two_boxes:
        plus, minus = max(value, Decimal(0)), max(-value, Decimal(0))
    else:
        plus = value if Box.PLUS in definition.boxes else Decimal(0)
        minus = value if Box.MINUS in definition.boxes else Decimal(0)

    if definition.rule is None:
        status = FieldStatus.ANSWERED
    else:
        status = FieldStatus.COMPUTED if plus or minus else FieldStatus.EMPTY
    if definition.preprinted:
        status = FieldStatus.PREPRINTED
    return FilledField(
        definition.key,
        definition,
        _box(plus, definition.unit),
        _box(minus, definition.unit),
        value,
        status,
        trace,
    )


def _whole(rule: Rule, inputs: Inputs) -> Decimal:
    result = evaluate(rule, inputs)
    # The whole difference has a value, so each side has one too.
    assert isinstance(result, Decimal)
    return result


def _box(amount: Decimal, unit: Unit) -> Money | Decimal | None:
    if not amount:
        return None
    return Money(int(amount) * 100) if unit == Unit.SEK else amount


# --- Checks of the whole form ---


def _statement_rules(
    fields: Mapping[FieldKey, FilledField], parts: frozenset[str]
) -> Iterator[tuple[FilledField, tuple[Accounts, ...]]]:
    """The fields of the given parts that read accounts, with what they read."""
    for field in fields.values():
        definition = field.definition
        if definition is None or definition.part not in parts or definition.rule is None:
            continue
        if rules := tuple(n for n in walk(definition.rule) if isinstance(n, Accounts)):
            yield field, rules


def _shows(rule: Accounts, account: AccountNumber) -> bool:
    """Whether the rule takes in the closing balance. The change of the year is the whole
    balance only on the income statement, which starts every year from zero."""
    whole = rule.measure == Measure.CLOSING or (
        rule.measure == Measure.CHANGE and account.is_income_statement()
    )
    return whole and rule.covers(account)


def _account_problems(
    fields: Mapping[FieldKey, FilledField], balances: Mapping[AccountNumber, Balance]
) -> list[Problem]:
    statements = tuple(_statement_rules(fields, _STATEMENT_PARTS))
    problems: list[Problem] = []
    for account, balance in balances.items():
        if not balance.closing.ore:
            continue
        keys = tuple(f.key for f, rules in statements if any(_shows(r, account) for r in rules))
        if not keys:
            message = f"konto {account.value} har saldo men inget fält tar med det"
            problems.append(Problem(ProblemCode.UNMAPPED_ACCOUNT, message, account))
        elif len(keys) > 1:
            names = ", ".join(map(str, keys))
            message = f"konto {account.value} tas med av flera fält: {names}"
            problems.append(Problem(ProblemCode.ACCOUNT_USED_TWICE, message, account, keys))
    return problems


def _hides_a_balance(fields: Mapping[FieldKey, FilledField], problems: Sequence[Problem]) -> bool:
    """Whether an account may belong to a field of the balance sheet that is not defined."""
    return any(f.definition is None for f in fields.values()) and any(
        p.code == ProblemCode.UNMAPPED_ACCOUNT and p.account and p.account.is_balance_sheet()
        for p in problems
    )


def _balance_difference(fields: Mapping[FieldKey, FilledField]) -> Money | None:
    """Assets less equity and liabilities on INK2R, as the rounded fields give them."""
    difference = 0
    found = False
    for field, rules in _statement_rules(fields, frozenset({_BALANCE_SHEET_PART})):
        classes = {
            number // 1000
            for rule in rules
            for span in rule.ranges
            for number in (span.first.value, span.last.value)
        }
        assets = AccountClass.ASSETS in classes
        owed = AccountClass.EQUITY_AND_LIABILITIES in classes
        if not assets and not owed:
            continue
        if field.value is None:
            return None
        found = True
        difference += int(field.value) * (assets - owed)
    return Money(difference * 100) if found else None
