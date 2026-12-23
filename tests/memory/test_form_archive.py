"""Acceptance and property tests for the form archive, bound to specs/data/blankettarkiv.feature.

What the spec leaves open and these tests settle:

- ``FormArchive(conn)`` works in the caller's transaction, like ``CaseBank``.
- ``propose`` also keeps a proposal that ``check`` refuses and lists why in ``errors``.
  ``save`` is what refuses it.
- ``ArchiveError.code`` is ``STALE``, ``NOT_VERIFIED`` or the code of the check that failed.
- ``definition`` and ``form`` return a ``Version`` or ``None``.
- A field is named by its ``FieldKey``, a form by its code and a parameter by its name.
  Versions are numbered from 1 per such name.
- A definition with the same ``valid_from`` as an earlier one replaces it. A year and its
  first period are the same start.
- ``at(moment)`` returns something that can be read like the archive, ``snapshot`` included.
- ``export`` returns a string and ``load`` reads a text file.
"""

from __future__ import annotations

import io
import json
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from threading import Thread
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from conftest import ROOT, Database
from hypothesis import HealthCheck, assume, settings
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import ProgrammingError

from my_accountant.db.session import tenant_session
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
    evaluate,
)
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.memory.form_archive import ArchiveError, FormArchive, FormProposal, Version

scenarios("data/blankettarkiv.feature")

SOURCE = "SKV 294 utgåva 25, punkt 4.6"
REASONING = "Schablonintäkten räknas på fonderna vid årets ingång."
EMIL = "Emil"
RATE = "statslåneräntan"
P4 = TaxPeriod(2026, 4)
YEAR_2026 = tuple(TaxPeriod(2026, number) for number in range(1, 5))


# --- Databases ---
# The archive is shared by everyone, so every test starts with an empty one of its own.


def _autocommit(db: Database, statement: str) -> None:
    with db.owner.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(statement))


@pytest.fixture(scope="module")
def template(db: Database) -> str:
    """A migrated database that nothing is ever written to."""
    name = f"mall_{uuid4().hex}"
    _autocommit(db, f"CREATE DATABASE {name}")
    engine = create_engine(db.owner.url.set(database=name))
    config = Config(ROOT / "alembic.ini")
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
    engine.dispose()
    return name


@contextmanager
def empty_database(db: Database, template: str) -> Generator[Database]:
    name = f"arkiv_{uuid4().hex}"
    _autocommit(db, f"CREATE DATABASE {name} TEMPLATE {template}")
    engines = [create_engine(e.url.set(database=name)) for e in (db.owner, db.app, db.sync)]
    try:
        yield Database(*engines)
    finally:
        for engine in engines:
            engine.dispose()
        _autocommit(db, f"DROP DATABASE {name} WITH (FORCE)")


# --- Definitions ---


def key(name: str) -> FieldKey:
    return FieldKey.parse(name)


def form_of(*periods: TaxPeriod, name: str = "Inkomstdeklaration 2") -> FormDefinition:
    fields = ("1.1", "1.16", "4.3c", "4.6a", "4.15")
    return FormDefinition(
        code="ink2",
        name=name,
        company_forms=frozenset({CompanyForm.AB}),
        parts=("INK2R", "INK2S"),
        deadline_rules=("R-FRIST-10",),
        index={FieldKey("ink2", f): f"Fält {f}" for f in fields},
        verified_periods=tuple(VerifiedPeriod(p, SOURCE) for p in periods),
    )


def definition_of(
    name: str,
    label: str = "Skattemässigt resultat",
    *,
    rule: Rule | None = None,
    examples: tuple[Example, ...] = (),
    valid_from: TaxPeriod | int = 2025,
    valid_to: TaxPeriod | int | None = None,
) -> FieldDefinition:
    return FieldDefinition(
        key=key(name),
        label=label,
        part="INK2S",
        unit=Unit.SEK,
        boxes=frozenset({Box.PLUS}),
        valid_from=valid_from,
        valid_to=valid_to,
        guidance="Kort vägledning.",
        source=SOURCE,
        rule=rule,
        preprinted=False,
        questions=(),
        examples=examples,
        sru=None,
    )


def fetching(name: str, other: str, *, expected: int = 500) -> FieldDefinition:
    """A field that takes the value of another field."""
    inputs = Inputs(fields={key(other): Decimal(500)})
    return definition_of(name, rule=Field(other), examples=(Example(inputs, Decimal(expected)),))


def rated(name: str) -> FieldDefinition:
    """A field whose rule reads a tax parameter."""
    inputs = Inputs(parameters={RATE: Decimal("0.02")})
    rule = Product(Constant(Decimal(1000)), Parameter(RATE))
    return definition_of(name, rule=rule, examples=(Example(inputs, Decimal(20)),), valid_to=2025)


def rate(value: str, year: int = 2025) -> TaxParameter:
    return TaxParameter(RATE, Decimal(value), "andel", year, year, "Riksgälden")


Definition = FieldDefinition | FormDefinition | TaxParameter


def field_in(version: Version | None) -> FieldDefinition:
    assert version is not None
    found: object = version.definition
    assert isinstance(found, FieldDefinition)
    return found


# --- Context ---


@dataclass
class Ctx:
    db: Database
    tenant: UUID
    proposals: list[FormProposal] = field(default_factory=lambda: [])
    definition: FieldDefinition | None = None
    found: Version | None = None
    code: str | None = None
    archive: Archive | None = None
    denied: list[str] = field(default_factory=lambda: [])

    def use[T](self, action: Callable[[FormArchive], T], tenant: UUID | None = None) -> T:
        with tenant_session(self.db.app, tenant or self.tenant) as conn:
            return action(FormArchive(conn))

    def propose(self, definition: Definition, reasoning: str = REASONING) -> FormProposal:
        proposal = self.use(lambda a: a.propose(definition, reasoning))
        self.proposals.append(proposal)
        return proposal

    def approve(self, proposal: FormProposal, by: str = EMIL) -> Version:
        return self.use(lambda a: a.save(proposal.id, by))

    def save(self, definition: Definition) -> Version:
        return self.approve(self.propose(definition))

    def refused(self, action: Callable[[FormArchive], object]) -> str:
        with pytest.raises(ArchiveError) as caught:
            self.use(action)
        return caught.value.code

    def read(self, name: str, period: TaxPeriod = P4) -> Version | None:
        return self.use(lambda a: a.definition(key(name), period))

    def history(self, what: FieldKey | str) -> list[Version]:
        return self.use(lambda a: list(a.history(what)))

    def snapshot(self) -> Archive:
        return self.use(lambda a: a.snapshot())

    def gaps(self) -> set[FieldKey]:
        return self.use(lambda a: set(a.gaps("ink2")))


@pytest.fixture
def ctx(db: Database, template: str) -> Iterator[Ctx]:
    with empty_database(db, template) as empty:
        yield Ctx(empty, empty.new_tenant())


@pytest.fixture
def ink2(ctx: Ctx) -> Ctx:
    """An archive where INK2 is checked for the tax years that end in 2026."""
    ctx.save(form_of(*YEAR_2026))
    ctx.proposals.clear()
    return ctx


# --- Scenarios ---


@given(parsers.parse('ett förslag till definition av "{name}"'))
def _(ink2: Ctx, name: str) -> None:
    ink2.propose(definition_of(name))


@given(parsers.parse('ett förslag till definition av "{name}" med ett resonemang'))
def _(ink2: Ctx, name: str) -> None:
    ink2.definition = definition_of(name)
    ink2.propose(ink2.definition, REASONING)


@given(parsers.parse('version 1 av "{name}"'))
def _(ink2: Ctx, name: str) -> None:
    ink2.definition = definition_of(name)
    assert ink2.save(ink2.definition).number == 1


@given(parsers.parse('version 1 av "{name}" som gäller beskattningsår som går ut 2025'))
def _(ink2: Ctx, name: str) -> None:
    ink2.save(form_of(TaxPeriod(2025, 4), *YEAR_2026))
    ink2.definition = definition_of(name, valid_to=2025)
    assert ink2.save(ink2.definition).number == 1


@given(parsers.parse('version 1 och version 2 av "{name}"'))
def _(ink2: Ctx, name: str) -> None:
    ink2.definition = definition_of(name)
    second = definition_of(name, "Ändrad rubrik")
    assert [ink2.save(ink2.definition).number, ink2.save(second).number] == [1, 2]


@given("en blankett, ett fält i två versioner och en skatteparameter")
def _(ink2: Ctx) -> None:
    ink2.save(definition_of("ink2 4.3c"))
    ink2.definition = definition_of("ink2 4.3c", "Ändrad rubrik")
    ink2.save(ink2.definition)
    ink2.save(rate("0.02"))


@given(parsers.parse('två förslag som båda bygger på version 1 av "{name}"'))
def _(ink2: Ctx, name: str) -> None:
    ink2.save(definition_of(name))
    ink2.proposals.clear()
    ink2.definition = definition_of(name, "Den första ändringen")
    ink2.propose(ink2.definition)
    ink2.propose(definition_of(name, "Den andra ändringen"))


@given("att det första är godkänt")
def _(ink2: Ctx) -> None:
    ink2.approve(ink2.proposals[0])


@given(parsers.parse('en definition av "{name}" som sparats i en session för ett bolag'))
def _(ink2: Ctx, name: str) -> None:
    ink2.definition = definition_of(name)
    ink2.save(ink2.definition)


@given(parsers.parse('att "INK2" är kontrollerad till och med perioden "{period}"'))
def _(ctx: Ctx, period: str) -> None:
    assert TaxPeriod.parse(period) == YEAR_2026[-1]
    ctx.save(form_of(*YEAR_2026))
    ctx.save(definition_of("ink2 1.1"))


@given("ett arkiv med definitioner i flera versioner")
def _(ink2: Ctx) -> None:
    ink2.save(rate("0.0196"))
    ink2.save(rate("0.0255", 2026))
    ink2.save(rated("ink2 4.6a"))
    ink2.save(definition_of("ink2 4.3c"))
    ink2.save(definition_of("ink2 4.3c", "Ändrad rubrik"))
    ink2.save(definition_of("ink2 1.16", "Förnybar el", valid_to=TaxPeriod(2026, 3)))
    ink2.save(definition_of("ink2 1.16", "Gåvor", valid_from=P4))
    ink2.save(definition_of("ink2 4.15"))
    ink2.use(lambda a: a.withdraw(key("ink2 4.15"), 1, "Fel punkt", EMIL))
    ink2.save(form_of(*YEAR_2026, name="Aktiebolagets deklaration"))


@when(parsers.parse('"{name}" läses för perioden "{period}"'))
def _(ctx: Ctx, name: str, period: str) -> None:
    try:
        ctx.found = ctx.read(name, TaxPeriod.parse(period))
    except ArchiveError as error:
        ctx.code = error.code


@when("Emil godkänner förslaget")
def _(ink2: Ctx) -> None:
    ink2.approve(ink2.proposals[0])


@when("en ny definition godkänns")
def _(ink2: Ctx) -> None:
    assert ink2.definition is not None
    ink2.save(replace(ink2.definition, label="Ändrad rubrik"))


@when("en definition som gäller 2025 till 2026 godkänns")
def _(ink2: Ctx) -> None:
    assert ink2.definition is not None
    ink2.definition = replace(ink2.definition, valid_to=2026)
    ink2.save(ink2.definition)


@when("version 2 dras tillbaka")
def _(ink2: Ctx) -> None:
    ink2.use(lambda a: a.withdraw(key("ink2 4.3c"), 2, "Fel rubrik", EMIL))


@when("kärnans arkiv hämtas")
def _(ink2: Ctx) -> None:
    ink2.archive = ink2.snapshot()


@when("det andra godkänns")
def _(ink2: Ctx) -> None:
    ink2.code = ink2.refused(lambda a: a.save(ink2.proposals[1].id, EMIL))


@when(parsers.parse('"{name}" läses i en session för ett annat bolag'))
def _(ink2: Ctx, name: str) -> None:
    other = ink2.db.new_tenant()
    ink2.found = ink2.use(lambda a: a.definition(key(name), P4), other)


@when('rollen "app" försöker ändra eller radera versionen')
def _(ink2: Ctx) -> None:
    for table, column in archive_tables(ink2.db):
        for statement in (
            f"DELETE FROM {table}",
            f"UPDATE {table} SET {column} = {column}",
            f"TRUNCATE {table} CASCADE",
        ):
            with (
                pytest.raises(ProgrammingError, match="permission denied"),
                tenant_session(ink2.db.app, ink2.tenant) as conn,
            ):
                conn.execute(text(statement))
            ink2.denied.append(statement)


@when("det exporteras och läses in i en tom databas", target_fixture="copy")
def _(ink2: Ctx, db: Database, template: str) -> Iterator[Ctx]:
    with empty_database(db, template) as empty:
        yield load_into(empty, ink2.use(lambda a: a.export()))


@then("finns ingen definition")
def _(ctx: Ctx) -> None:
    assert ctx.code is None
    assert ctx.found is None


@then(parsers.parse('finns version 1 av "{name}"'))
def _(ink2: Ctx, name: str) -> None:
    ink2.found = ink2.read(name)
    assert ink2.found is not None
    assert ink2.found.number == 1


@then(parsers.parse('gäller version 2 för perioderna "{first}" och "{second}"'))
def _(ink2: Ctx, first: str, second: str) -> None:
    for period in (first, second):
        found = ink2.read("ink2 4.6a", TaxPeriod.parse(period))
        assert found is not None
        assert (found.number, field_in(found)) == (2, ink2.definition)


@then(parsers.parse('finns ingen definition av "{name}"'))
def _(ink2: Ctx, name: str) -> None:
    assert ink2.read(name) is None
    assert ink2.snapshot().fields == ()


@then("båda versionerna finns kvar i historiken")
def _(ink2: Ctx) -> None:
    history = ink2.history(key("ink2 4.3c"))
    assert [(v.number, field_in(v).label) for v in history] == [
        (1, "Skattemässigt resultat"),
        (2, "Ändrad rubrik"),
    ]


@then("innehåller det blanketten, fältets senaste version och skatteparametern")
def _(ink2: Ctx) -> None:
    assert ink2.definition is not None
    assert ink2.archive == Archive((form_of(*YEAR_2026),), (ink2.definition,), (rate("0.02"),))


@then("versionen visar resonemanget, källan, vem som godkände och när")
def _(ink2: Ctx) -> None:
    found = ink2.found
    assert found is not None
    assert field_in(found) == ink2.definition
    assert field_in(found).source == SOURCE
    assert (found.reasoning, found.approved_by, found.withdrawal) == (REASONING, EMIL, None)
    assert found.approved_at.tzinfo is not None
    assert abs((datetime.now(UTC) - found.approved_at).total_seconds()) < 60


@then("gäller version 2")
def _(ink2: Ctx) -> None:
    found = ink2.read("ink2 4.3c")
    assert found is not None
    assert (found.number, field_in(found).label) == (2, "Ändrad rubrik")


@then("version 1 finns kvar i historiken")
def _(ink2: Ctx) -> None:
    history = ink2.history(key("ink2 4.3c"))
    assert [version.number for version in history] == [1, 2]
    assert field_in(history[0]) == ink2.definition


@then(parsers.parse('blir felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.code == code


@then("är definitionen densamma")
def _(ink2: Ctx) -> None:
    assert field_in(ink2.found) == ink2.definition


@then("nekar databasen")
def _(ink2: Ctx) -> None:
    assert ink2.denied
    assert [field_in(v) for v in ink2.history(key("ink2 1.1"))] == [ink2.definition]


@then("är definitionerna och historiken desamma")
def _(ink2: Ctx, copy: Ctx) -> None:
    assert_same(ink2, copy)


# --- Helpers for export and the tables ---


def archive_tables(db: Database) -> list[tuple[str, str]]:
    """Every table in the schema of the archive, with one of its columns."""
    with db.owner.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT format('%I.%I', table_schema, table_name), quote_ident(column_name)"
                " FROM information_schema.columns JOIN information_schema.tables"
                " USING (table_schema, table_name)"
                " WHERE table_schema = 'kompetens' AND table_type = 'BASE TABLE'"
                " AND ordinal_position = 1"
            )
        ).all()
    assert rows, "there are no tables in the schema kompetens"
    return [(row[0], row[1]) for row in rows]


def load_into(db: Database, exported: str) -> Ctx:
    copy = Ctx(db, db.new_tenant())
    copy.use(lambda a: a.load(io.StringIO(exported)))
    return copy


NAMES: tuple[FieldKey | str, ...] = (
    "ink2",
    RATE,
    "q",
    *(key(f"ink2 {f}") for f in ("1.1", "1.16", "4.3c", "4.6a", "4.15")),
)


def answers(ctx: Ctx, period: TaxPeriod) -> list[Version | str | None]:
    """What the form and every field give for a period, or why they give nothing."""
    reads: list[Callable[[FormArchive], Version | None]] = [lambda a: a.form("ink2", period)]
    for what in NAMES:
        if isinstance(what, FieldKey):
            reads.append(lambda a, w=what: a.definition(w, period))
    found: list[Version | str | None] = []
    for read in reads:
        try:
            found.append(ctx.use(read))
        except ArchiveError as error:
            found.append(error.code)
    return found


def assert_same(original: Ctx, copy: Ctx) -> None:
    """The same history, and the same answers now and at every earlier moment."""
    histories = {what: original.history(what) for what in NAMES}
    assert histories["ink2"]
    for what in NAMES:
        assert copy.history(what) == histories[what]
    assert copy.gaps() == original.gaps()
    assert copy.snapshot() == original.snapshot()
    for period in YEAR_2026:
        assert answers(copy, period) == answers(original, period)
    moments = {version.approved_at for versions in histories.values() for version in versions}
    for moment in moments:
        for what in NAMES:
            assert copy.use(lambda a, m=moment, w=what: list(a.at(m).history(w))) == original.use(
                lambda a, m=moment, w=what: list(a.at(m).history(w))
            )


# --- Invariants ---

words = st.text(st.characters(codec="utf-8", exclude_characters="\x00"), max_size=12)
sources = words.filter(lambda t: t.strip() != "")
numbers = st.decimals(-(10**6), 10**6, places=4)
money = st.integers(-(10**12), 10**12).map(Money)
accounts = st.integers(1000, 8999).map(AccountNumber)
ranges = st.tuples(accounts, accounts).map(
    lambda pair: AccountRange(*sorted(pair, key=lambda account: account.value))
)

leaves = st.one_of(
    st.builds(
        Accounts,
        st.lists(ranges, min_size=1, max_size=2).map(tuple),
        st.lists(ranges, max_size=2).map(tuple),
        st.sampled_from(Measure),
    ),
    st.builds(Field, st.sampled_from(["x 1", "x 22"]), st.booleans()),
    st.just(Parameter("p")),
    st.just(Answer("svar")),
    st.just(YearMonths()),
    st.builds(Constant, numbers),
)


def _operations(inner: st.SearchStrategy[Rule]) -> st.SearchStrategy[Rule]:
    operands = st.lists(inner, min_size=1, max_size=3)
    return st.one_of(
        operands.map(lambda o: Sum(*o)),
        operands.map(lambda o: Product(*o)),
        operands.map(lambda o: Min(*o)),
        operands.map(lambda o: Max(*o)),
        st.builds(Difference, inner, inner),
        st.builds(Quotient, inner, inner),
        st.builds(When, inner, st.sampled_from(Comparison), inner, inner, inner),
    )


rules: st.SearchStrategy[Rule] = st.recursive(leaves, _operations, max_leaves=5)

field_values = st.fixed_dictionaries({key("x 1"): numbers, key("x 22"): numbers})
example_inputs = st.builds(
    Inputs,
    fields=field_values,
    previous=field_values,
    balances=st.dictionaries(accounts, st.builds(Balance, money, money), max_size=3),
    parameters=st.fixed_dictionaries({"p": numbers}),
    answers=st.fixed_dictionaries({"svar": numbers}),
    year_months=st.none() | st.integers(1, 18),
)

VALIDITIES: tuple[tuple[TaxPeriod | int, TaxPeriod | int | None], ...] = (
    (2025, 2025),
    (2026, TaxPeriod(2026, 2)),
    (TaxPeriod(2026, 3), None),
)

# The parameter that generated rules read, and the form of the fields they point at.
P = TaxParameter("p", Decimal("0.5"), "andel", 2025, None, "Riksgälden")
X = FormDefinition(
    code="x",
    name="X",
    company_forms=frozenset({CompanyForm.EF}),
    parts=(),
    deadline_rules=(),
    index={key("x 1"): "Ett", key("x 22"): "Tjugotvå"},
    verified_periods=(),
)


@st.composite
def definitions(draw: st.DrawFn, name: str) -> FieldDefinition:
    """A definition that passes the check."""
    valid_from, valid_to = draw(st.sampled_from(VALIDITIES))
    rule = draw(st.none() | rules)
    examples: tuple[Example, ...] = ()
    if rule is not None:
        inputs = draw(example_inputs)
        months = 12 if inputs.year_months is None else inputs.year_months
        expected = evaluate(rule, replace(inputs, year_months=months))
        assume(isinstance(expected, Decimal) and abs(expected) < 10**30)
        assert isinstance(expected, Decimal)
        examples = (Example(inputs, expected),)
    return FieldDefinition(
        key=key(name),
        label=draw(words),
        part=draw(words),
        unit=draw(st.sampled_from(Unit)),
        boxes=draw(st.sets(st.sampled_from(Box), min_size=1).map(frozenset)),
        valid_from=valid_from,
        valid_to=valid_to,
        guidance=draw(words),
        source=draw(sources),
        rule=rule,
        preprinted=draw(st.booleans()),
        questions=tuple(draw(st.lists(words, max_size=2))),
        examples=examples,
        sru=draw(st.none() | words),
    )


slow = settings(
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)


@settings(slow, max_examples=30)
@for_all(definitions("ink2 1.1"), words)
def test_exactly_what_was_proposed_is_saved(
    db: Database, template: str, proposed: FieldDefinition, reasoning: str
) -> None:
    assume(reasoning.strip() != "")
    with empty_database(db, template) as empty:
        ctx = Ctx(empty, empty.new_tenant())
        for given_first in (form_of(*YEAR_2026), X, P):
            ctx.save(given_first)
        proposal = ctx.propose(proposed, reasoning)
        assert not proposal.errors
        saved = ctx.approve(proposal)
        assert (field_in(saved), saved.reasoning) == (proposed, reasoning)
        assert ctx.history(proposed.key) == [saved]


@st.composite
def changes(draw: st.DrawFn) -> list[Definition | int]:
    """New definitions, and numbers that pick a version to withdraw."""
    change = st.one_of(
        definitions("ink2 1.1"),
        definitions("ink2 1.16"),
        st.builds(
            TaxParameter,
            name=st.just("q"),
            value=st.decimals(allow_nan=False, allow_infinity=False),
            unit=words,
            valid_from=st.sampled_from([2025, 2026, TaxPeriod(2026, 2)]),
            valid_to=st.none() | st.just(2027),
            source=sources,
        ),
        st.sampled_from(YEAR_2026).map(lambda period: form_of(period, name=str(period))),
        st.integers(0, 20),
    )
    return draw(st.lists(change, max_size=6))


@settings(slow, max_examples=15)
@for_all(changes())
def test_an_exported_and_loaded_archive_is_the_same(
    db: Database, template: str, steps: list[Definition | int]
) -> None:
    with empty_database(db, template) as first, empty_database(db, template) as second:
        ctx = Ctx(first, first.new_tenant())
        for given_first in (form_of(*YEAR_2026), X, P):
            ctx.save(given_first)
        saved: list[tuple[FieldKey, int]] = []
        for step in steps:
            if not isinstance(step, int):
                version = ctx.save(step)
                if isinstance(step, FieldDefinition):
                    saved.append((step.key, version.number))
            elif saved:
                what, number = saved.pop(step % len(saved))
                ctx.use(lambda a, w=what, n=number: a.withdraw(w, n, "Fel", EMIL))
        exported = ctx.use(lambda a: a.export())
        json.loads(exported)
        copy = load_into(second, exported)
        assert_same(ctx, copy)
        assert copy.history("x") == ctx.history("x")
        assert copy.history("p") == ctx.history("p")


# --- Rules from the spec without a scenario ---


def test_a_proposal_that_fails_the_check_is_never_saved(ink2: Ctx) -> None:
    proposal = ink2.propose(fetching("ink2 1.1", "ink2 4.15", expected=999))
    assert [error.code for error in proposal.errors] == ["EXAMPLE_MISMATCH"]
    assert ink2.refused(lambda a: a.save(proposal.id, EMIL)) == "EXAMPLE_MISMATCH"
    assert ink2.history(key("ink2 1.1")) == []


def test_the_code_of_a_form_is_saved_as_in_the_keys_of_its_fields(ctx: Ctx) -> None:
    proposal = ctx.propose(replace(form_of(*YEAR_2026), code="INK2"))
    assert proposal.definition == form_of(*YEAR_2026)
    assert ctx.approve(proposal).definition == form_of(*YEAR_2026)
    ctx.save(definition_of("ink2 1.1"))
    for code in ("ink2", "INK2"):
        assert [version.number for version in ctx.history(code)] == [1]
        found = ctx.use(lambda a, c=code: a.form(c, P4))
        assert found is not None and found.definition == form_of(*YEAR_2026)
        gaps = set(ctx.use(lambda a, c=code: a.gaps(c)))
        assert gaps == set(form_of().index) - {key("ink2 1.1")}


def _checked_with(source: str) -> FormDefinition:
    checked = (VerifiedPeriod(P4, SOURCE), VerifiedPeriod(YEAR_2026[0], source))
    return replace(form_of(), verified_periods=checked)


@pytest.mark.parametrize(
    "definition",
    [
        replace(rate("0.02"), source=""),
        replace(rate("0.02"), source="  "),
        _checked_with(""),
        _checked_with("  "),
    ],
)
def test_a_parameter_or_a_form_without_a_source_is_never_saved(
    ctx: Ctx, definition: Definition
) -> None:
    proposal = ctx.propose(definition)
    assert [error.code for error in proposal.errors] == ["MISSING_SOURCE"]
    assert ctx.refused(lambda a: a.save(proposal.id, EMIL)) == "MISSING_SOURCE"
    assert ctx.history(RATE) == ctx.history("ink2") == []


def test_a_form_that_is_not_checked_for_any_period_needs_no_source(ctx: Ctx) -> None:
    assert ctx.save(form_of()).number == 1


@pytest.mark.parametrize("approved", [True, False], ids=["a version", "only a proposal"])
def test_an_export_is_only_loaded_into_an_empty_archive(ctx: Ctx, approved: bool) -> None:
    exported = ctx.use(lambda a: a.export())
    proposal = ctx.propose(rate("0.02"))
    if approved:
        ctx.approve(proposal)
    before = ctx.use(lambda a: a.export())
    assert ctx.refused(lambda a: a.load(io.StringIO(exported))) == "NOT_EMPTY"
    assert ctx.use(lambda a: a.export()) == before


def test_the_check_is_made_again_when_saving(ink2: Ctx) -> None:
    proposal = ink2.propose(rated("ink2 4.6a"))
    assert [error.code for error in proposal.errors] == ["UNKNOWN_PARAMETER"]
    ink2.save(rate("0.02"))
    assert ink2.approve(proposal).number == 1


def test_a_parameter_withdrawn_since_the_proposal_stops_the_save(ink2: Ctx) -> None:
    ink2.save(rate("0.02"))
    proposal = ink2.propose(rated("ink2 4.6a"))
    assert not proposal.errors
    ink2.use(lambda a: a.withdraw(RATE, 1, "Fel värde", EMIL))
    assert ink2.refused(lambda a: a.save(proposal.id, EMIL)) == "UNKNOWN_PARAMETER"
    assert ink2.history(key("ink2 4.6a")) == []


def test_two_proposals_that_together_close_a_ring_are_not_both_saved(ink2: Ctx) -> None:
    first = ink2.propose(fetching("ink2 1.1", "ink2 4.15"))
    second = ink2.propose(fetching("ink2 4.15", "ink2 1.1"))
    assert not first.errors and not second.errors
    ink2.approve(first)
    assert ink2.refused(lambda a: a.save(second.id, EMIL)) == "CYCLE"


def _save_while_another_save_is_open(ctx: Ctx, first: FormProposal, second: FormProposal) -> str:
    """Save ``second`` before the transaction that saved ``first`` has committed."""
    outcome: list[str] = []

    def save_second() -> None:
        try:
            ctx.approve(second)
        except ArchiveError as error:
            outcome.append(error.code)
        except Exception as error:
            outcome.append(repr(error))
        else:
            outcome.append("saved")

    thread = Thread(target=save_second, daemon=True)
    with tenant_session(ctx.db.app, ctx.tenant) as conn:
        FormArchive(conn).save(first.id, EMIL)
        thread.start()
        time.sleep(0.5)
    thread.join(10)
    assert not thread.is_alive()
    [result] = outcome
    return result


def test_two_saves_at_the_same_time_do_not_both_change_a_field(ink2: Ctx) -> None:
    first = ink2.propose(definition_of("ink2 1.1", "Den första"))
    second = ink2.propose(definition_of("ink2 1.1", "Den andra"))
    assert _save_while_another_save_is_open(ink2, first, second) == "STALE"
    assert len(ink2.history(key("ink2 1.1"))) == 1


def test_two_saves_at_the_same_time_cannot_close_a_ring(ink2: Ctx) -> None:
    first = ink2.propose(fetching("ink2 1.1", "ink2 4.15"))
    second = ink2.propose(fetching("ink2 4.15", "ink2 1.1"))
    assert _save_while_another_save_is_open(ink2, first, second) == "CYCLE"


def test_a_refused_save_leaves_nothing_even_if_the_error_is_handled(ink2: Ctx) -> None:
    proposal = ink2.propose(fetching("ink2 1.1", "ink2 4.15", expected=999))

    def save_and_go_on(archive: FormArchive) -> None:
        with pytest.raises(ArchiveError):
            archive.save(proposal.id, EMIL)

    ink2.use(save_and_go_on)
    assert ink2.history(key("ink2 1.1")) == []


def test_a_proposal_is_not_saved_twice(ink2: Ctx) -> None:
    proposal = ink2.propose(definition_of("ink2 1.1"))
    ink2.approve(proposal)
    assert ink2.refused(lambda a: a.save(proposal.id, EMIL)) == "STALE"
    assert len(ink2.history(key("ink2 1.1"))) == 1


def test_a_first_definition_can_also_be_stale(ink2: Ctx) -> None:
    first = ink2.propose(definition_of("ink2 1.1", "Den första"))
    second = ink2.propose(definition_of("ink2 1.1", "Den andra"))
    ink2.approve(first)
    assert ink2.refused(lambda a: a.save(second.id, EMIL)) == "STALE"


def test_a_change_to_another_field_does_not_make_a_proposal_stale(ink2: Ctx) -> None:
    proposal = ink2.propose(definition_of("ink2 1.1"))
    ink2.save(definition_of("ink2 4.15"))
    assert ink2.approve(proposal).number == 1


def test_a_withdrawal_makes_a_proposal_stale(ink2: Ctx) -> None:
    ink2.save(definition_of("ink2 1.1"))
    proposal = ink2.propose(definition_of("ink2 1.1", "Ändrad rubrik"))
    ink2.use(lambda a: a.withdraw(key("ink2 1.1"), 1, "Fel källa", EMIL))
    assert ink2.refused(lambda a: a.save(proposal.id, EMIL)) == "STALE"


def test_a_withdrawn_version_stops_applying_but_stays(ink2: Ctx) -> None:
    proposed = definition_of("ink2 1.1")
    ink2.save(proposed)
    ink2.use(lambda a: a.withdraw(key("ink2 1.1"), 1, "Fel källa", "Revisorn"))
    assert ink2.read("ink2 1.1") is None
    assert key("ink2 1.1") in ink2.gaps()
    [version] = ink2.history(key("ink2 1.1"))
    assert (version.number, field_in(version)) == (1, proposed)
    assert version.withdrawal is not None
    assert (version.withdrawal.reason, version.withdrawal.approved_by) == ("Fel källa", "Revisorn")
    assert version.withdrawal.at >= version.approved_at
    # A number is never used again.
    assert ink2.save(proposed).number == 2
    assert field_in(ink2.read("ink2 1.1")) == proposed


def test_a_field_can_mean_different_things_in_different_periods(ink2: Ctx) -> None:
    electricity = definition_of("ink2 1.16", "Förnybar el", valid_to=TaxPeriod(2026, 3))
    gifts = definition_of("ink2 1.16", "Gåvor", valid_from=P4)
    assert [ink2.save(electricity).number, ink2.save(gifts).number] == [1, 2]
    assert field_in(ink2.read("ink2 1.16", TaxPeriod(2026, 3))) == electricity
    assert field_in(ink2.read("ink2 1.16", P4)) == gifts


def test_the_rule_of_an_earlier_year_is_not_used(ink2: Ctx) -> None:
    ink2.save(definition_of("ink2 1.1", valid_from=2025, valid_to=2025))
    assert ink2.read("ink2 1.1", P4) is None


@pytest.mark.parametrize("period", [TaxPeriod(2025, 4), TaxPeriod(2027, 1)])
def test_only_checked_periods_can_be_read(ink2: Ctx, period: TaxPeriod) -> None:
    ink2.save(definition_of("ink2 1.1"))
    assert ink2.refused(lambda a: a.definition(key("ink2 1.1"), period)) == "NOT_VERIFIED"
    assert ink2.refused(lambda a: a.form("ink2", period)) == "NOT_VERIFIED"


def test_a_new_version_of_a_form_replaces_the_old(ink2: Ctx) -> None:
    extended = form_of(*YEAR_2026, TaxPeriod(2027, 1))
    assert ink2.save(extended).number == 2
    found = ink2.use(lambda a: a.form("ink2", TaxPeriod(2027, 1)))
    assert found is not None
    assert (found.number, found.definition) == (2, extended)
    history = ink2.history("ink2")
    assert [version.definition for version in history] == [form_of(*YEAR_2026), extended]


def test_parameters_are_versioned_like_fields(ink2: Ctx) -> None:
    values = (rate("0.0196"), rate("0.0255", 2026), rate("0.02"))
    assert [ink2.save(value).number for value in values] == [1, 2, 3]
    assert [version.definition for version in ink2.history(RATE)] == list(values)
    # The corrected value of 2025 has replaced the old one, so nothing is in conflict.
    assert not ink2.propose(rated("ink2 4.6a")).errors


def test_the_gaps_are_the_fields_without_a_saved_definition(ink2: Ctx) -> None:
    everything = set(form_of().index)
    assert ink2.gaps() == everything
    ink2.propose(definition_of("ink2 4.15"))
    assert ink2.gaps() == everything
    ink2.save(definition_of("ink2 1.1"))
    assert ink2.gaps() == everything - {key("ink2 1.1")}


def test_the_archive_can_be_read_as_it_was(ink2: Ctx) -> None:
    old = definition_of("ink2 1.1", "Gammal rubrik")
    ink2.save(old)
    earlier = datetime.now(UTC)
    ink2.save(definition_of("ink2 1.1", "Ny rubrik"))
    ink2.save(definition_of("ink2 4.15"))
    ink2.save(form_of(*YEAR_2026, TaxPeriod(2027, 1)))
    between = datetime.now(UTC)
    ink2.use(lambda a: a.withdraw(key("ink2 4.15"), 1, "Fel", EMIL))

    before = ink2.use(lambda a: a.at(earlier).definition(key("ink2 1.1"), P4))
    assert field_in(before) == old
    assert ink2.use(lambda a: [v.number for v in a.at(earlier).history(key("ink2 1.1"))]) == [1]
    assert ink2.use(lambda a: a.at(earlier).definition(key("ink2 4.15"), P4)) is None
    assert key("ink2 4.15") in ink2.use(lambda a: set(a.at(earlier).gaps("ink2")))
    checked_later = TaxPeriod(2027, 1)
    assert (
        ink2.refused(lambda a: a.at(earlier).definition(key("ink2 1.1"), checked_later))
        == "NOT_VERIFIED"
    )
    assert field_in(ink2.read("ink2 1.1", checked_later)).label == "Ny rubrik"
    # A later withdrawal does not change what applied before it.
    assert ink2.use(lambda a: a.at(between).definition(key("ink2 4.15"), P4)) is not None
    assert ink2.read("ink2 4.15") is None


# --- Replacing a definition, and the kernel's archive ---


def labels(archive: Archive) -> list[str]:
    return sorted(found.label for found in archive.fields)


def test_a_definition_with_the_same_start_replaces_one_that_ends_elsewhere(ink2: Ctx) -> None:
    ink2.save(form_of(TaxPeriod(2025, 4), *YEAR_2026))
    ink2.save(definition_of("ink2 1.16", "Förnybar el"))
    # The field is ended, so that it can get another meaning.
    ended = definition_of("ink2 1.16", "Förnybar el till 2025", valid_to=2025)
    assert ink2.save(ended).number == 2
    assert field_in(ink2.read("ink2 1.16", TaxPeriod(2025, 4))) == ended
    assert ink2.read("ink2 1.16", P4) is None
    assert ink2.save(definition_of("ink2 1.16", "Gåvor", valid_from=2026)).number == 3
    assert field_in(ink2.read("ink2 1.16", TaxPeriod(2025, 4))) == ended
    assert field_in(ink2.read("ink2 1.16", P4)).label == "Gåvor"
    assert labels(ink2.snapshot()) == ["Förnybar el till 2025", "Gåvor"]


def test_a_year_and_its_first_period_are_the_same_start(ink2: Ctx) -> None:
    ink2.save(definition_of("ink2 1.1", "Gammal", valid_from=2025))
    new = definition_of("ink2 1.1", "Ny", valid_from=TaxPeriod(2025, 1), valid_to=2026)
    assert ink2.save(new).number == 2
    assert labels(ink2.snapshot()) == ["Ny"]


@pytest.mark.parametrize(
    ("valid_from", "valid_to"),
    [
        (TaxPeriod(2026, 1), None),  # starts inside the first
        (2024, 2025),  # starts before the first and reaches into it
        (2025, None),  # replaces the first, but also reaches into the second
    ],
)
def test_a_definition_that_overlaps_another_is_refused(
    ink2: Ctx, valid_from: TaxPeriod | int, valid_to: TaxPeriod | int | None
) -> None:
    ink2.save(definition_of("ink2 1.16", "Förnybar el", valid_to=TaxPeriod(2026, 2)))
    ink2.save(definition_of("ink2 1.16", "Gåvor", valid_from=TaxPeriod(2026, 3)))
    proposal = ink2.propose(
        definition_of("ink2 1.16", "Krockar", valid_from=valid_from, valid_to=valid_to)
    )
    assert [error.code for error in proposal.errors] == ["OVERLAPPING_VALIDITY"]
    assert ink2.refused(lambda a: a.save(proposal.id, EMIL)) == "OVERLAPPING_VALIDITY"
    assert labels(ink2.snapshot()) == ["Förnybar el", "Gåvor"]


def test_a_replaced_version_with_another_end_does_not_come_back(ink2: Ctx) -> None:
    ink2.save(form_of(TaxPeriod(2025, 4), *YEAR_2026))
    ink2.save(definition_of("ink2 4.6a", valid_to=2025))
    ink2.save(definition_of("ink2 4.6a", valid_to=2026))
    ink2.use(lambda a: a.withdraw(key("ink2 4.6a"), 2, "Fel värde", EMIL))
    assert ink2.read("ink2 4.6a", TaxPeriod(2025, 4)) is None
    assert key("ink2 4.6a") in ink2.gaps()
    assert ink2.snapshot().fields == ()


def test_a_replaced_version_applies_again_only_when_proposed_again(ink2: Ctx) -> None:
    old = definition_of("ink2 1.1", "Gammal")
    ink2.save(old)
    ink2.save(definition_of("ink2 1.1", "Ny"))
    ink2.use(lambda a: a.withdraw(key("ink2 1.1"), 2, "Fel", EMIL))
    assert ink2.save(old).number == 3
    assert field_in(ink2.read("ink2 1.1")) == old


def test_a_parameter_is_replaced_and_withdrawn_like_a_field(ink2: Ctx) -> None:
    ink2.save(rate("0.02"))
    extended = TaxParameter(RATE, Decimal("0.02"), "andel", 2025, 2026, "Riksgälden")
    ink2.save(extended)
    assert ink2.snapshot().parameters == (extended,)
    ink2.use(lambda a: a.withdraw(RATE, 2, "Fel värde", EMIL))
    assert ink2.snapshot().parameters == ()


def test_a_replaced_form_does_not_come_back(ink2: Ctx) -> None:
    renamed = form_of(*YEAR_2026, name="Aktiebolagets deklaration")
    ink2.save(renamed)
    assert ink2.snapshot().forms == (renamed,)
    ink2.use(lambda a: a.withdraw("ink2", 2, "Fel namn", EMIL))
    assert ink2.snapshot().forms == ()
    assert ink2.refused(lambda a: a.form("ink2", P4)) == "NOT_VERIFIED"


def test_a_proposal_is_not_part_of_the_kernels_archive(ctx: Ctx) -> None:
    ctx.propose(form_of(*YEAR_2026))
    ctx.propose(definition_of("ink2 1.1"))
    ctx.propose(rate("0.02"))
    assert ctx.snapshot() == Archive((), (), ())


def periods_of(found: FieldDefinition) -> tuple[TaxPeriod, TaxPeriod]:
    first, last = found.valid_from, found.valid_to
    if isinstance(first, int):
        first = TaxPeriod(first, 1)
    if last is None:
        last = TaxPeriod(9999, 4)
    elif isinstance(last, int):
        last = TaxPeriod(last, 4)
    return first, last


@settings(slow, max_examples=15)
@for_all(changes())
def test_the_archive_at_a_moment_gives_the_snapshot_of_that_moment(
    db: Database, template: str, steps: list[Definition | int]
) -> None:
    with empty_database(db, template) as empty:
        ctx = Ctx(empty, empty.new_tenant())
        seen = [(datetime.now(UTC), ctx.snapshot())]
        saved: list[tuple[FieldKey, int]] = []
        for step in (form_of(*YEAR_2026), X, P, *steps):
            if not isinstance(step, int):
                version = ctx.save(step)
                if isinstance(step, FieldDefinition):
                    saved.append((step.key, version.number))
            elif saved:
                what, number = saved.pop(step % len(saved))
                ctx.use(lambda a, w=what, n=number: a.withdraw(w, n, "Fel", EMIL))
            seen.append((datetime.now(UTC), ctx.snapshot()))
        for moment, snapshot in seen:
            assert ctx.use(lambda a, m=moment: a.at(m).snapshot()) == snapshot
        # What can be read for a period is what the snapshot holds for it.
        current = ctx.snapshot()
        for name in ("ink2 1.1", "ink2 1.16"):
            for period in YEAR_2026:
                holds = [
                    found
                    for found in current.fields
                    if found.key == key(name)
                    and periods_of(found)[0] <= period <= periods_of(found)[1]
                ]
                assert len(holds) <= 1
                try:
                    version = ctx.read(name, period)
                except ArchiveError as error:
                    assert error.code == "NOT_VERIFIED"
                else:
                    assert holds == ([] if version is None else [field_in(version)])


def _privileges(conn: Connection, role: str, table: str) -> set[str]:
    query = text("SELECT has_table_privilege(:role, :table, :privilege)")
    return {
        privilege
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
        if conn.execute(query, {"role": role, "table": table, "privilege": privilege}).scalar()
    }


def test_the_roles_have_only_the_rights_of_the_spec(ctx: Ctx) -> None:
    tables = [table for table, _ in archive_tables(ctx.db)]
    with ctx.db.owner.connect() as conn:
        for table in tables:
            assert _privileges(conn, "app", table) == {"SELECT", "INSERT"}
            assert _privileges(conn, "sync", table) == set()
            column_update = text("SELECT has_any_column_privilege('app', :table, 'UPDATE')")
            assert not conn.execute(column_update, {"table": table}).scalar()
        with_tenant = text(
            "SELECT table_name FROM information_schema.columns"
            " WHERE table_schema = 'kompetens' AND column_name = 'tenant_id'"
        )
        assert conn.execute(with_tenant).all() == []


def test_the_sync_role_cannot_reach_the_archive(ctx: Ctx) -> None:
    for table, _ in archive_tables(ctx.db):
        with (
            pytest.raises(ProgrammingError, match="permission denied"),
            ctx.db.sync.connect() as conn,
        ):
            conn.execute(text(f"SELECT * FROM {table}"))
