"""Acceptance and property tests for the case bank, bound to specs/minne/arenden.feature."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import pytest
from conftest import Database
from hypothesis import given as for_all
from hypothesis import settings
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from sqlalchemy.exc import DataError, DBAPIError, ProgrammingError

from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.session import tenant_session
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.memory.cases import (
    Case,
    CaseBank,
    CaseDraft,
    CaseErrorCode,
    CaseEventKind,
    CaseFilters,
    CaseHit,
    CaseIntake,
    CaseKind,
    CaseStatus,
    IntakeKind,
    InvalidDrafts,
    Span,
    SplitResult,
    state_after,
    versions_of,
)

scenarios("minne/arenden.feature")

DEBT = "Konto 2440 har en skuld på 12 500 kr till Kontorsbolaget som ingen känner igen."
HOTEL = "Kvittot för hotellet i Malmö saknas."
TEXT = f"{DEBT}\n{HOTEL}"


def span_of(source: str, part: str) -> Span:
    start = source.index(part)
    return Span(start, start + len(part))


def draft_of(part: str, source: str = TEXT, title: str = "Att reda ut") -> CaseDraft:
    return CaseDraft(title=title, source_spans=(span_of(source, part),))


@dataclass
class Ctx:
    db: Database
    tenant: UUID
    text: str = TEXT
    source_name: str | None = None
    result: SplitResult | None = None
    error: InvalidDrafts | None = None
    hits: list[CaseHit] = field(default_factory=lambda: [])
    refusal: str = ""

    def use[T](self, action: Callable[[CaseBank], T], tenant: UUID | None = None) -> T:
        with tenant_session(self.db.app, tenant or self.tenant) as conn:
            return action(CaseBank(conn))

    def intake(self) -> CaseIntake:
        return self.use(lambda bank: bank.add_intake(self.text, "Emil", self.source_name))

    def split(self, *drafts: CaseDraft) -> SplitResult:
        intake = self.intake()
        self.result = self.use(lambda bank: bank.split(intake, drafts, "Emil"))
        return self.result

    def case(self, number: int = 1) -> Case:
        found = self.use(lambda bank: bank.get(number))
        assert found is not None
        return found

    def search(self, question: str = "", filters: CaseFilters | None = None) -> list[int]:
        hits = self.use(lambda bank: bank.search(question, filters or CaseFilters()))
        return [hit.case.number for hit in hits]


@pytest.fixture
def ctx(db: Database) -> Ctx:
    return Ctx(db, db.new_tenant())


# --- Scenarios ---


@given("att tenant A har klistrat in texten")
def _(ctx: Ctx, docstring: str) -> None:
    ctx.text = docstring
    assert docstring == TEXT


@given(parsers.parse('ett ärende för den första meningen med motparten "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.split(CaseDraft("Okänd skuld", (span_of(TEXT, DEBT),), counterparty=name))


@given("ett ärende för den första meningen")
def _(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))


@given(parsers.parse('ett ärende med anteckningen "{note}"'))
def _(ctx: Ctx, note: str) -> None:
    ctx.split(draft_of(DEBT))
    ctx.use(lambda bank: bank.add_note(1, note, "Emil"))


@given(parsers.parse('ett ärende med titeln "{title}"'))
def _(ctx: Ctx, title: str) -> None:
    ctx.split(draft_of(DEBT, title=title))


@when(parsers.parse('titeln ändras till "{title}"'))
def _(ctx: Ctx, title: str) -> None:
    ctx.use(lambda bank: bank.update(1, "Emil", title=title))


@when(parsers.parse("databasens ägare försöker {action} {table}"))
def _(ctx: Ctx, action: str, table: str) -> None:
    change = {
        "case_events": "note = 'Annat'",
        "case_intakes": "text = 'Annat'",
        "cases": "intake_id = intake_id",
    }[table]
    statement = {
        "ändra": f"UPDATE {table} SET {change}",
        "radera": f"DELETE FROM {table}",
        "tömma": f"TRUNCATE {table} CASCADE",
    }[action]
    with pytest.raises(DBAPIError) as caught, ctx.db.owner.begin() as conn:
        conn.execute(text(statement))
    ctx.refusal = str(caught.value.orig)
    assert f"{table} is only added to" in ctx.refusal


@then("vägrar databasen")
def _(ctx: Ctx) -> None:
    assert "is only added to" in ctx.refusal
    assert len(ctx.use(lambda bank: bank.history(1))) == 2


@then("har ärendet två versioner med var sin tidpunkt")
def _(ctx: Ctx) -> None:
    first, second = ctx.use(lambda bank: bank.versions(1))
    assert (first.number, second.number) == (1, 2)
    assert first.event.at < second.event.at


@then(parsers.parse('är titeln "{old}" i version 1 och "{new}" i version 2'))
def _(ctx: Ctx, old: str, new: str) -> None:
    for number, title in ((1, old), (2, new)):
        case = ctx.use(lambda bank, n=number: bank.at_version(1, n))
        assert case is not None and case.title == title


@given(parsers.parse('text som är tolkad ur filen "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    ctx.source_name = name


@given("två ärenden för tenant A")
@when("texten delas upp i ett ärende per mening")
@when("texten sparas och delas upp")
def _(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT), draft_of(HOTEL))


@when("bara den första meningen görs till ett ärende")
def _(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))


@when(parsers.parse('den första meningen görs till ett ärende med beloppet "{amount}"'))
def _(ctx: Ctx, amount: str) -> None:
    draft = CaseDraft("Skuld", (span_of(TEXT, DEBT),), amounts=(Money.parse(amount),))
    with pytest.raises(InvalidDrafts) as caught:
        ctx.split(draft_of(HOTEL), draft)
    ctx.error = caught.value


@when(parsers.re(r'tenant (?P<tenant>[AB]) söker efter "(?P<question>[^"]+)"'))
def _(ctx: Ctx, tenant: str, question: str) -> None:
    who = ctx.tenant if tenant == "A" else ctx.db.new_tenant()
    ctx.hits = list(ctx.use(lambda bank: bank.search(question), who))


@when("ärendet stängs")
def _(ctx: Ctx) -> None:
    ctx.use(lambda bank: bank.update(1, "Emil", status=CaseStatus.CLOSED))


@when("det första kopplas till det andra")
def _(ctx: Ctx) -> None:
    ctx.use(lambda bank: bank.link(1, 2, "Emil"))


@then("finns två öppna ärenden")
def _(ctx: Ctx) -> None:
    assert ctx.result is not None
    assert [case.number for case in ctx.result.cases] == [1, 2]
    assert [ctx.case(n).status for n in (1, 2)] == [CaseStatus.OPEN] * 2


@then("pekar varje ärende på sin mening i texten")
def _(ctx: Ctx) -> None:
    assert [ctx.case(n).excerpt for n in (1, 2)] == [DEBT, HOTEL]


@then("är den inklistrade texten oförändrad")
def _(ctx: Ctx) -> None:
    intake = ctx.use(lambda bank: bank.intake(ctx.case().intake_id))
    assert intake is not None
    assert intake.text == TEXT
    assert (intake.kind, intake.source_name, intake.added_by) == (IntakeKind.PASTED, None, "Emil")


@then(parsers.parse('redovisas "{part}" som otäckt'))
def _(ctx: Ctx, part: str) -> None:
    assert ctx.result is not None
    assert ctx.result.uncovered == (span_of(TEXT, part),)


@then(parsers.parse('underkänns det med felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.error is not None
    [error] = ctx.error.errors
    assert (error.code, error.draft) == (code, 1)
    assert "15 200,00" in error.message.replace("\xa0", " ")


@then("sparas inget ärende")
def _(ctx: Ctx) -> None:
    assert ctx.search() == []


@then("är ärendet en av träffarna")
def _(ctx: Ctx) -> None:
    assert 1 in [hit.case.number for hit in ctx.hits]


@then(parsers.parse('hittas det fortfarande med status "{status}"'))
def _(ctx: Ctx, status: str) -> None:
    [hit] = ctx.use(lambda bank: bank.search("Kontorsbolaget"))
    assert hit.case.status.label == status


@then("finns anteckningen kvar i historiken")
def _(ctx: Ctx) -> None:
    events = ctx.use(lambda bank: bank.history(1))
    kinds = [event.kind for event in events]
    assert kinds == [CaseEventKind.CREATED, CaseEventKind.NOTE, CaseEventKind.CHANGED]
    assert events[1].note == "Fakturan betalades två gånger"
    assert {event.by for event in events} == {"Emil"}


@then("får den inga träffar")
def _(ctx: Ctx) -> None:
    assert ctx.hits == []


@then(parsers.parse('visar varje ärende att källan är "{name}"'))
def _(ctx: Ctx, name: str) -> None:
    assert [ctx.case(n).source_name for n in (1, 2)] == [name, name]


@then("finns ingen kopia av filen i ärendebanken")
def _(ctx: Ctx) -> None:
    intake = ctx.use(lambda bank: bank.intake(ctx.case().intake_id))
    assert intake is not None and intake.kind == IntakeKind.FILE
    with ctx.db.owner.connect() as conn:
        binary = conn.execute(
            text(
                "SELECT table_name FROM information_schema.columns"
                " WHERE table_schema = 'public' AND data_type = 'bytea'"
            )
        ).all()
    assert binary == []


@then("visar båda ärendena kopplingen")
def _(ctx: Ctx) -> None:
    assert (ctx.case(1).related, ctx.case(2).related) == ((2,), (1,))


# --- Invariants ---

words = st.text(st.characters(categories=("L", "N", "P", "Z"), include_characters="\n"), max_size=9)


@st.composite
def texts_and_spans(draw: st.DrawFn) -> tuple[str, list[tuple[Span, ...]]]:
    source = draw(st.text("ab å1.\n\t", min_size=1, max_size=40).filter(lambda t: t.strip() != ""))
    spans = st.tuples(st.integers(0, len(source) - 1), st.integers(1, len(source))).map(
        lambda pair: Span(min(pair[0], pair[1] - 1), max(pair[0] + 1, pair[1]))
    )
    spans = spans.filter(lambda span: source[span.start : span.end].strip() != "")
    return source, draw(st.lists(st.lists(spans, min_size=1, max_size=2).map(tuple), max_size=3))


@settings(max_examples=30, deadline=None)
@for_all(texts_and_spans())
def test_every_character_is_covered_or_reported(
    db: Database, given_text: tuple[str, list[tuple[Span, ...]]]
) -> None:
    source, groups = given_text
    ctx = Ctx(db, db.new_tenant(), text=source)
    result = ctx.split(*(CaseDraft("Ärende", spans) for spans in groups))
    covered = {i for spans in groups for span in spans for i in range(span.start, span.end)}
    reported = {i for span in result.uncovered for i in range(span.start, span.end)}
    assert not covered & reported
    assert all(source[i].isspace() for i in set(range(len(source))) - covered - reported)
    assert all(source[s.start : s.end].strip() == source[s.start : s.end] for s in result.uncovered)


changes = st.one_of(
    st.fixed_dictionaries({"status": st.sampled_from(CaseStatus)}),
    st.fixed_dictionaries({"title": words.filter(lambda t: t.strip() != "")}),
    st.fixed_dictionaries({"summary": words, "next_step": st.none() | words}),
    st.fixed_dictionaries({"amounts": st.lists(st.integers(-9, 10**14).map(Money)).map(tuple)}),
    st.fixed_dictionaries({"tags": st.lists(words).map(tuple), "counterparty": st.none() | words}),
    st.fixed_dictionaries({"financial_year": st.none() | st.integers(1990, 2100)}),
    st.just("note"),
    st.just("link"),
)


@settings(max_examples=25, deadline=None)
@for_all(st.lists(changes, max_size=6))
def test_the_current_state_follows_from_the_events(db: Database, steps: list[object]) -> None:
    ctx = Ctx(db, db.new_tenant())
    ctx.split(draft_of(DEBT), draft_of(HOTEL))
    for step in steps:
        if step == "note":
            ctx.use(lambda bank: bank.add_note(1, "En anteckning", "Emil"))
        elif step == "link":
            ctx.use(lambda bank: bank.link(1, 2, "Emil"))
        else:
            ctx.use(lambda bank, c=step: bank.update(1, "Emil", **c))  # type: ignore[arg-type]
    for number in (1, 2):
        case = ctx.case(number)
        state = state_after(ctx.use(lambda bank, n=number: bank.history(n)))
        assert state == {name: getattr(case, name) for name in state}
        assert {"title", "status", "related", "source_spans", "amounts"} <= state.keys()
        events = ctx.use(lambda bank, n=number: bank.history(n))
        versions = versions_of(events)
        assert [version.event for version in versions] == list(events)
        assert [version.state for version in versions] == [
            state_after(events[:count]) for count in range(1, len(events) + 1)
        ]
        assert ctx.use(lambda bank, n=number: bank.at_version(n, len(events))) == case  # noqa: B023
    intake = ctx.use(lambda bank: bank.intake(ctx.case().intake_id))
    assert intake is not None and intake.text == TEXT


# --- What must be in the source ---


def not_in_source(ctx: Ctx, source: str, **metadata: object) -> int:
    """How many values of a draft for the whole text are refused."""
    ctx.text = source
    draft = CaseDraft("Ärende", (Span(0, len(source)),), **metadata)  # type: ignore[arg-type]
    try:
        ctx.split(draft)
    except InvalidDrafts as invalid:
        assert {error.code for error in invalid.errors} == {CaseErrorCode.NOT_IN_SOURCE}
        return len(invalid.errors)
    return 0


@pytest.mark.parametrize(
    "written",
    ["12 500 kr", "12500,00", "12\xa0500", "12.500,00 kr", "12500:-", "-12 500,00", "12 500."],
)
def test_the_same_amount_can_be_written_in_many_ways(ctx: Ctx, written: str) -> None:
    source = f"Konto 2440: {written} saknas"
    assert not_in_source(ctx, source, amounts=(Money(1250000),)) == 0
    assert not_in_source(ctx, source, amounts=(Money(50000), Money(1250001))) == 2


@pytest.mark.parametrize(
    "source",
    [
        "2025-01-12 500,00 Hotell",
        "2025-01 500,00 Hotell",
        "AB12 500 kr",
        "12/1 500,00 Hotell",
        "A12 500 kr",
        "2440,500",
        "7 000-500 kr",
    ],
)
def test_a_date_or_voucher_number_is_not_part_of_the_amount(ctx: Ctx, source: str) -> None:
    assert not_in_source(ctx, source, amounts=(Money(50000),)) == 0
    assert not_in_source(ctx, source, amounts=(Money(1250000), Money(150000))) == 2


def test_accounts_can_be_listed_without_blanks(ctx: Ctx) -> None:
    accounts = (AccountNumber(2440), AccountNumber(2641))
    assert not_in_source(ctx, "Konton: 2440,2641", accounts=accounts) == 0
    assert not_in_source(ctx, "Belopp: 2440,50 och 2641.00", accounts=accounts) == 2


def test_accounts_and_voucher_numbers_must_be_in_the_source(ctx: Ctx) -> None:
    source = "A\xa012 och l5 ligger på 2440, inte 24401 eller B4401. 1 930 kr i 3 delar."
    refs = tuple(VoucherNumber.parse(number) for number in ("A12", "L5"))
    accounts = (AccountNumber(2440),)
    assert not_in_source(ctx, source, voucher_refs=refs, accounts=accounts) == 0
    wrong_refs = tuple(VoucherNumber.parse(number) for number in ("A1", "D12", "I3"))
    assert not_in_source(ctx, source, voucher_refs=wrong_refs) == 3
    assert not_in_source(ctx, source, accounts=(AccountNumber(1930), AccountNumber(4401))) == 2


def test_only_the_excerpt_counts_as_the_source(ctx: Ctx) -> None:
    draft = CaseDraft("Hotell", (span_of(TEXT, HOTEL),), accounts=(AccountNumber(2440),))
    with pytest.raises(InvalidDrafts):
        ctx.split(draft)


def test_every_problem_is_reported_at_once(ctx: Ctx) -> None:
    drafts = (
        CaseDraft(" ", (Span(0, 5),)),
        CaseDraft("Utanför", (Span(0, len(TEXT) + 1),)),
        CaseDraft("Tomt", (Span(5, 5),)),
        CaseDraft("Utan källa", ()),
        CaseDraft("Blankt", (Span(len(DEBT), len(DEBT) + 1),)),
    )
    with pytest.raises(InvalidDrafts) as caught:
        ctx.split(*drafts)
    assert [(error.draft, error.code) for error in caught.value.errors] == [
        (0, "MISSING_TITLE"),
        (1, "INVALID_SPAN"),
        (2, "INVALID_SPAN"),
        (3, "INVALID_SPAN"),
        (4, "INVALID_SPAN"),
    ]


def test_a_failed_split_leaves_nothing_even_if_the_error_is_handled(ctx: Ctx) -> None:
    intake = ctx.intake()

    def split_and_go_on(bank: CaseBank) -> None:
        with pytest.raises(DataError):
            bank.split(intake, [draft_of(DEBT), draft_of(HOTEL, title="Hotell\x00")], "Emil")

    ctx.use(split_and_go_on)
    assert ctx.search() == []


def test_a_failed_update_leaves_nothing_even_if_the_error_is_handled(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))
    unknown: Any = "KLAR"

    def update_and_go_on(bank: CaseBank) -> None:
        with pytest.raises(ValueError):
            bank.update(1, "Emil", status=unknown)

    ctx.use(update_and_go_on)
    assert len(ctx.use(lambda bank: bank.history(1))) == 1


def test_metadata_can_be_added_later_without_being_in_the_source(ctx: Ctx) -> None:
    ctx.split(draft_of(HOTEL))
    refs = (VoucherNumber.parse("A12"),)
    ctx.use(lambda bank: bank.update(1, "Emil", voucher_refs=refs))
    assert ctx.case().voucher_refs == refs


# --- Search ---


@pytest.fixture
def bank_of_three(ctx: Ctx) -> Ctx:
    ctx.split(
        CaseDraft(
            "Okänd leverantörsskuld",
            (span_of(TEXT, DEBT),),
            kind=CaseKind.UNEXPLAINED_ITEM,
            financial_year=2025,
            counterparty="Kontorsbolaget",
            accounts=(AccountNumber(2440),),
            amounts=(Money(1250000),),
            tags=("bokslut",),
        ),
        CaseDraft(
            "Resekvitto", (span_of(TEXT, HOTEL),), kind=CaseKind.MISSING_DOCUMENT, tags=("resa",)
        ),
    )
    ctx.text = "Fråga revisorn om periodiseringen."
    ctx.split(CaseDraft("Periodisering", (Span(0, len(ctx.text)),), kind=CaseKind.QUESTION))
    return ctx


@pytest.mark.parametrize(
    ("question", "first"),
    [
        ("vad var det där med hotellet?", 2),
        ("vad var det med hotelet i malmö", 2),
        ("leverantörsskulder", 1),
        ("2440", 1),
        ("vad skulle jag fråga revisorn?", 3),
        ("KONTORSBOLAGET", 1),
    ],
)
def test_a_vague_question_finds_the_case(bank_of_three: Ctx, question: str, first: int) -> None:
    assert bank_of_three.search(question)[0] == first


@pytest.mark.parametrize("question", ["elräkning", "2441", "'; DROP TABLE cases; --"])
def test_what_is_not_there_is_not_found(bank_of_three: Ctx, question: str) -> None:
    assert bank_of_three.search(question) == []
    assert len(bank_of_three.search()) == 3


def test_what_a_case_is_about_outranks_what_its_source_mentions(ctx: Ctx) -> None:
    """A long source passage mentions much that the case is not about."""
    ctx.text = "Hotellet i Malmö kostade mer än väntat. Fråga även Kontorsbolaget."
    whole = (Span(0, len(ctx.text)),)
    ctx.split(
        CaseDraft("Hotellet", whole),
        CaseDraft("Hyran", whole, counterparty="Kontorsbolaget"),
        CaseDraft("Annat", whole, summary="Resan till Malmö"),
        CaseDraft("Övrigt", whole),
    )
    for question, first in [("hotellet", 1), ("hotelet", 1), ("kontorsbolagt", 2), ("malmö", 3)]:
        assert ctx.search(question)[0] == first
        assert len(ctx.search(question)) == 4


def test_notes_and_summaries_can_be_searched(bank_of_three: Ctx) -> None:
    bank_of_three.use(lambda bank: bank.add_note(3, "Gäller försäkringspremien", "Emil"))
    bank_of_three.use(lambda bank: bank.update(1, "Emil", summary="Dubbelbetald faktura"))
    assert bank_of_three.search("försäkring") == [3]
    assert bank_of_three.search("dubbelbetald") == [1]
    bank_of_three.use(lambda bank: bank.update(3, "Emil", status=CaseStatus.WAITING))
    assert bank_of_three.search("försäkring") == [3]


def test_without_a_question_the_latest_change_comes_first(bank_of_three: Ctx) -> None:
    assert bank_of_three.search() == [3, 2, 1]
    bank_of_three.use(lambda bank: bank.add_note(1, "Ringt dem", "Emil"))
    assert bank_of_three.search() == [1, 3, 2]
    assert bank_of_three.search("vad var det där?") == [1, 3, 2]


@pytest.mark.parametrize(
    ("filters", "found"),
    [
        (CaseFilters(kind=CaseKind.MISSING_DOCUMENT), [2]),
        (CaseFilters(financial_year=2025), [1]),
        (CaseFilters(counterparty="kontorsbolaget"), [1]),
        (CaseFilters(account=AccountNumber(2440)), [1]),
        (CaseFilters(tag="resa"), [2]),
        (CaseFilters(status=(CaseStatus.CLOSED,)), [3]),
        (CaseFilters(status=(CaseStatus.OPEN, CaseStatus.WAITING)), [2, 1]),
        (CaseFilters(tag="resa", financial_year=2025), []),
    ],
)
def test_cases_can_be_filtered(bank_of_three: Ctx, filters: CaseFilters, found: list[int]) -> None:
    bank_of_three.use(lambda bank: bank.update(3, "Emil", status=CaseStatus.CLOSED))
    assert bank_of_three.search("", filters) == found


def test_a_filter_also_applies_to_a_question(bank_of_three: Ctx) -> None:
    filters = CaseFilters(kind=CaseKind.QUESTION)
    assert bank_of_three.search("hotellet", filters) == []


# --- Rules from the spec without a scenario ---


def test_a_case_keeps_all_its_metadata(bank_of_three: Ctx) -> None:
    case = bank_of_three.case()
    assert case.kind == CaseKind.UNEXPLAINED_ITEM
    assert case.accounts == (AccountNumber(2440),)
    assert case.amounts == (Money(1250000),)
    assert (case.summary, case.next_step, case.voucher_refs) == ("", None, ())


def test_a_closed_case_can_be_opened_again(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))
    for status in (CaseStatus.CLOSED, CaseStatus.OPEN):
        ctx.use(lambda bank, s=status: bank.update(1, "Emil", status=s))
    assert ctx.case().status == CaseStatus.OPEN
    assert len(ctx.use(lambda bank: bank.history(1))) == 3


def test_an_update_that_changes_nothing_leaves_no_event(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))
    ctx.use(lambda bank: bank.update(1, "Emil", status=CaseStatus.OPEN))
    assert len(ctx.use(lambda bank: bank.history(1))) == 1


def test_an_earlier_version_is_the_whole_case_as_it_was(ctx: Ctx) -> None:
    ctx.split(CaseDraft("Skuld", (span_of(TEXT, DEBT),), "Oklart", tags=("bokslut",)))
    before = ctx.case()
    ctx.use(lambda bank: bank.update(1, "Emil", summary="", tags=(), status=CaseStatus.CLOSED))
    assert ctx.use(lambda bank: bank.at_version(1, 1)) == before
    for case, version in ((1, 0), (1, 3), (2, 1)):
        assert ctx.use(lambda bank, c=case, v=version: bank.at_version(c, v)) is None


@pytest.mark.parametrize("field", ["title", "summary", "counterparty"])
def test_a_replaced_text_is_still_found_but_weighs_less(ctx: Ctx, field: str) -> None:
    ctx.split(draft_of(DEBT), draft_of(DEBT))
    for number, words in ((1, "Traktorn"), (1, "Resan"), (2, "Traktorn")):
        changes: dict[str, Any] = {field: words}
        ctx.use(lambda bank, n=number, c=changes: bank.update(n, "Emil", **c))
    ctx.use(lambda bank: bank.add_note(1, "Senast ändrat", "Emil"))
    assert ctx.search("traktorn") == [2, 1]


def test_a_replaced_text_is_not_found_by_another_tenant(ctx: Ctx) -> None:
    other = Ctx(ctx.db, ctx.db.new_tenant())
    for each in (ctx, other):
        each.split(draft_of(DEBT))
    for title in ("Traktorn", "Resan"):
        ctx.use(lambda bank, t=title: bank.update(1, "Emil", title=t))
    assert (ctx.search("traktorn"), other.search("traktorn")) == ([1], [])


def test_a_text_can_be_split_in_several_rounds(ctx: Ctx) -> None:
    intake = ctx.intake()
    first = ctx.use(lambda bank: bank.split(intake, [draft_of(DEBT)], "Emil"))
    second = ctx.use(lambda bank: bank.split(intake, [draft_of(HOTEL)], "Emil"))
    assert first.uncovered == (span_of(TEXT, HOTEL),)
    assert second.uncovered == ()
    assert [case.number for case in second.cases] == [2]


def test_numbers_run_per_tenant(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT), draft_of(HOTEL))
    other = Ctx(ctx.db, ctx.db.new_tenant())
    result = other.split(draft_of(DEBT))
    assert [case.number for case in result.cases] == [1]


def test_nothing_reaches_another_tenants_cases(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))
    intake_id = ctx.case().intake_id
    intake = ctx.use(lambda bank: bank.intake(intake_id))
    assert intake is not None
    other = Ctx(ctx.db, ctx.db.new_tenant())
    assert other.use(lambda bank: bank.get(1)) is None
    assert other.use(lambda bank: bank.intake(intake_id)) is None
    assert other.use(lambda bank: bank.history(1)) == ()
    with pytest.raises(LookupError):
        other.use(lambda bank: bank.add_note(1, "Hej", "Emil"))
    with pytest.raises(LookupError):
        other.use(lambda bank: bank.split(intake, [draft_of(DEBT)], "Emil"))


def test_a_case_cannot_be_linked_to_itself_or_to_nothing(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))
    with pytest.raises(ValueError):
        ctx.use(lambda bank: bank.link(1, 1, "Emil"))
    with pytest.raises(LookupError):
        ctx.use(lambda bank: bank.link(1, 2, "Emil"))
    assert ctx.case().related == ()


def test_a_failed_link_leaves_nothing_even_if_the_error_is_handled(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT))

    def link_and_go_on(bank: CaseBank) -> None:
        with pytest.raises(LookupError):
            bank.link(1, 99, "Emil")

    ctx.use(link_and_go_on)
    assert ctx.case().related == ()
    assert len(ctx.use(lambda bank: bank.history(1))) == 1


@pytest.mark.parametrize("name", ["intake_id", "source_spans", "related", "färg"])
def test_only_metadata_can_be_updated(ctx: Ctx, name: str) -> None:
    ctx.split(draft_of(DEBT))
    changes: dict[str, Any] = {name: 7}
    with pytest.raises(ValueError):
        ctx.use(lambda bank: bank.update(1, "Emil", **changes))
    assert ctx.case().number == 1


def test_linking_twice_changes_nothing(ctx: Ctx) -> None:
    ctx.split(draft_of(DEBT), draft_of(HOTEL))
    ctx.use(lambda bank: bank.link(1, 2, "Emil"))
    ctx.use(lambda bank: bank.link(2, 1, "Emil"))
    assert (ctx.case(1).related, ctx.case(2).related) == ((2,), (1,))
    assert len(ctx.use(lambda bank: bank.history(1))) == 2


@pytest.mark.parametrize("blank", ["", " \n"])
def test_blank_text_is_refused(ctx: Ctx, blank: str) -> None:
    ctx.split(draft_of(DEBT))
    attempts: list[Callable[[CaseBank], object]] = [
        lambda bank: bank.add_intake(blank, "Emil"),
        lambda bank: bank.add_intake(TEXT, blank),
        lambda bank: bank.add_intake(TEXT, "Emil", blank),
        lambda bank: bank.add_note(1, blank, "Emil"),
        lambda bank: bank.add_note(1, "Hej", blank),
        lambda bank: bank.update(1, "Emil", title=blank),
        lambda bank: bank.update(1, blank, title="Ny"),
    ]
    for attempt in attempts:
        with pytest.raises(ValueError):
            ctx.use(attempt)
    assert len(ctx.use(lambda bank: bank.history(1))) == 1


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM cases",
        "DELETE FROM case_events",
        "DELETE FROM case_intakes",
        "UPDATE case_events SET note = 'Annat'",
        "UPDATE case_intakes SET text = 'Annat'",
        "UPDATE cases SET number = 7",
    ],
)
def test_the_database_refuses_to_lose_a_case(ctx: Ctx, statement: str) -> None:
    ctx.split(draft_of(DEBT))
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        tenant_session(ctx.db.app, ctx.tenant) as conn,
    ):
        conn.execute(text(statement))
