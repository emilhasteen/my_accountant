"""The case bank: things that are left to sort out, kept until they are.

The text a case comes from is saved word for word. Everything that happens to a
case is an event, and its current state follows from them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, TypedDict, Unpack
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping, text

from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.rows import query_all
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money


class IntakeKind(StrEnum):
    PASTED = "PASTED"
    FILE = "FILE"


class CaseStatus(StrEnum):
    OPEN = "OPEN"
    WAITING = "WAITING"
    CLOSED = "CLOSED"

    @property
    def label(self) -> str:
        """The status in Swedish."""
        return {"OPEN": "öppet", "WAITING": "väntar", "CLOSED": "klart"}[self]


class CaseKind(StrEnum):
    UNEXPLAINED_ITEM = "UNEXPLAINED_ITEM"
    MISSING_DOCUMENT = "MISSING_DOCUMENT"
    CORRECTION = "CORRECTION"
    QUESTION = "QUESTION"
    TASK = "TASK"
    OTHER = "OTHER"


class CaseEventKind(StrEnum):
    CREATED = "CREATED"
    CHANGED = "CHANGED"
    NOTE = "NOTE"


class CaseErrorCode(StrEnum):
    NOT_IN_SOURCE = "NOT_IN_SOURCE"
    MISSING_TITLE = "MISSING_TITLE"
    INVALID_SPAN = "INVALID_SPAN"


@dataclass(frozen=True, slots=True)
class CaseError:
    """What is wrong with a draft, by its index. ``message`` is in Swedish."""

    draft: int
    code: CaseErrorCode
    message: str


class InvalidDrafts(ValueError):
    """At least one draft was wrong, so no case was created."""

    def __init__(self, errors: Sequence[CaseError]) -> None:
        super().__init__("; ".join(error.message for error in errors))
        self.errors = tuple(errors)


@dataclass(frozen=True, slots=True, order=True)
class Span:
    """A part of a source text, as ``text[start:end]``."""

    start: int
    end: int


@dataclass(frozen=True, slots=True)
class CaseIntake:
    """A source text, word for word. For a file it is what was read out of it."""

    id: UUID
    text: str
    kind: IntakeKind
    source_name: str | None
    added_by: str
    added_at: datetime


@dataclass(frozen=True)
class CaseDraft:
    """A proposed case. What is not known is left empty."""

    title: str
    source_spans: tuple[Span, ...]
    summary: str = ""
    status: CaseStatus = CaseStatus.OPEN
    kind: CaseKind = CaseKind.OTHER
    financial_year: int | None = None
    """The calendar year in which the financial year ends."""
    counterparty: str | None = None
    accounts: tuple[AccountNumber, ...] = ()
    amounts: tuple[Money, ...] = ()
    voucher_refs: tuple[VoucherNumber, ...] = ()
    """Numbers in ``financial_year``, since Fortnox starts over every year."""
    tags: tuple[str, ...] = ()
    next_step: str | None = None


@dataclass(frozen=True, kw_only=True)
class Case(CaseDraft):
    number: int
    related: tuple[int, ...]
    intake_id: UUID
    source_name: str | None
    excerpt: str
    """The parts of the source text that the case is about."""
    updated_at: datetime


class CaseChanges(TypedDict, total=False):
    """What can be changed about a case. Its source cannot."""

    title: str
    summary: str
    status: CaseStatus
    kind: CaseKind
    financial_year: int | None
    counterparty: str | None
    accounts: tuple[AccountNumber, ...]
    amounts: tuple[Money, ...]
    voucher_refs: tuple[VoucherNumber, ...]
    tags: tuple[str, ...]
    next_step: str | None


@dataclass(frozen=True, slots=True)
class CaseEvent:
    kind: CaseEventKind
    at: datetime
    by: str
    note: str | None
    changes: Mapping[str, object]
    """The new value of every field that changed."""


@dataclass(frozen=True, slots=True)
class CaseVersion:
    """A case as an event left it. The first version is number 1."""

    number: int
    event: CaseEvent
    state: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class SplitResult:
    cases: tuple[Case, ...]
    uncovered: tuple[Span, ...]
    """The parts of the text that no case covers, without surrounding blanks."""


@dataclass(frozen=True, slots=True)
class CaseFilters:
    status: tuple[CaseStatus, ...] = ()
    kind: CaseKind | None = None
    financial_year: int | None = None
    counterparty: str | None = None
    account: AccountNumber | None = None
    tag: str | None = None


@dataclass(frozen=True, slots=True)
class CaseHit:
    case: Case
    score: float
    """How well the case matches the question. Only good for sorting."""


def state_after(events: Iterable[CaseEvent]) -> dict[str, object]:
    """The state that the events add up to."""
    state: dict[str, object] = {}
    for event in events:
        state.update(event.changes)
    return state


def versions_of(events: Iterable[CaseEvent]) -> tuple[CaseVersion, ...]:
    """What the case looked like after each event, oldest first."""
    versions: list[CaseVersion] = []
    state: dict[str, object] = {}
    for number, event in enumerate(events, 1):
        state = {**state, **event.changes}
        versions.append(CaseVersion(number, event, state))
    return tuple(versions)


class CaseBank:
    """The cases of the tenant of the given transaction."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def add_intake(self, source: str, added_by: str, source_name: str | None = None) -> CaseIntake:
        """Save a text word for word. ``source_name`` is the file it was read from, if any."""
        _require(source, "texten är tom")
        _require(added_by, "det saknas vem som lade in texten")
        if source_name is not None:
            _require(source_name, "filen saknar namn")
        kind = IntakeKind.PASTED if source_name is None else IntakeKind.FILE
        intake = CaseIntake(uuid4(), source, kind, source_name, added_by, datetime.now(UTC))
        self._conn.execute(
            text(
                "INSERT INTO case_intakes (id, text, kind, source_name, added_by, added_at)"
                " VALUES (:id, :text, :kind, :source_name, :added_by, :added_at)"
            ),
            {f.name: getattr(intake, f.name) for f in fields(intake)},
        )
        return intake

    def intake(self, intake_id: UUID) -> CaseIntake | None:
        found = query_all(
            self._conn, text("SELECT * FROM case_intakes WHERE id = :id"), id=intake_id
        )
        if not found:
            return None
        row = found[0]
        return CaseIntake(
            row["id"],
            row["text"],
            IntakeKind(row["kind"]),
            row["source_name"],
            row["added_by"],
            row["added_at"],
        )

    def split(
        self, intake: CaseIntake, drafts: Sequence[CaseDraft], created_by: str
    ) -> SplitResult:
        """Create a case per draft, or raise ``InvalidDrafts`` and create none.

        ``uncovered`` also counts cases from earlier splits of the same text.
        """
        _require(created_by, "det saknas vem som skapade ärendena")
        saved = self.intake(intake.id)
        if saved is None:
            raise LookupError(f"texten {intake.id} finns inte")
        errors = [
            error for i, draft in enumerate(drafts) for error in _errors(i, draft, saved.text)
        ]
        if errors:
            raise InvalidDrafts(errors)
        with self._conn.begin_nested():
            cases = tuple(self._create(saved, draft, created_by) for draft in drafts)
        covering = self._select("WHERE c.intake_id = :intake", intake=saved.id)
        spans = [span for case in covering for span in case.source_spans]
        return SplitResult(cases, _uncovered(saved.text, spans))

    def get(self, number: int) -> Case | None:
        found = self._select("WHERE c.number = :number", number=number)
        return found[0] if found else None

    def history(self, number: int) -> tuple[CaseEvent, ...]:
        """Everything that has happened to a case, oldest first."""
        query = text("SELECT * FROM case_events WHERE number = :number ORDER BY position")
        return tuple(
            CaseEvent(
                CaseEventKind(row["kind"]),
                row["at"],
                row["by"],
                row["note"],
                _decode(row["changes"]),
            )
            for row in query_all(self._conn, query, number=number)
        )

    def versions(self, number: int) -> tuple[CaseVersion, ...]:
        """Every version of a case, oldest first."""
        return versions_of(self.history(number))

    def at_version(self, number: int, version: int) -> Case | None:
        """The case as it was in one of its versions."""
        case = self.get(number)
        versions = self.versions(number)
        if case is None or not 1 <= version <= len(versions):
            return None
        then = versions[version - 1]
        state: dict[str, Any] = dict(then.state)
        return replace(case, **state, updated_at=then.event.at)

    def add_note(self, number: int, note: str, by: str) -> None:
        _require(note, "anteckningen är tom")
        self._change(number, by, {}, note)

    def update(self, number: int, by: str, **changes: Unpack[CaseChanges]) -> None:
        """Change metadata or status. Later findings need not be in the source text."""
        unknown = changes.keys() - CaseChanges.__annotations__.keys()
        if unknown:
            raise ValueError(f"går inte att ändra: {', '.join(sorted(unknown))}")
        if "title" in changes:
            _require(changes["title"], "ärendet saknar rubrik")
        self._change(number, by, dict(changes))

    def link(self, first: int, second: int, by: str) -> None:
        """Make two cases point to each other."""
        if first == second:
            raise ValueError("ett ärende kan inte kopplas till sig självt")
        cases = {number: self._locked(number) for number in sorted([first, second])}
        for number, other in [(first, second), (second, first)]:
            related = tuple(sorted({*cases[number].related, other}))
            self._change(number, by, {"related": related})

    def search(
        self, question: str = "", filters: CaseFilters | None = None, limit: int | None = None
    ) -> list[CaseHit]:
        """Cases that match any word of the question, the best first.

        Words are compared by their Swedish stem and, unless they hold digits, also
        with room for misspellings. What the case is about weighs more than what its
        source mentions, or what it used to say. A question without any telling word lists every
        case, the latest change first.
        """
        filters = filters or CaseFilters()
        found = self._rows(
            "match.score",
            """
            CROSS JOIN LATERAL (
                SELECT count(*) AS words, coalesce(sum(part.weight * CASE
                    WHEN lexeme = ANY(tsvector_to_array(to_tsvector('swedish', part.text)))
                    THEN 1
                    WHEN lexeme ~ '^[^0-9]{4,}$' AND word_similarity(lexeme, part.text) >= 0.5
                    THEN word_similarity(lexeme, part.text) / 2
                    ELSE 0 END), 0) AS score
                FROM unnest(tsvector_to_array(to_tsvector('swedish', :question))) AS lexeme
                CROSS JOIN (VALUES
                    (concat_ws(' ', c.state->>'title', c.state->>'counterparty'), 4),
                    (c.state->>'summary', 2),
                    (c.search_text, 1),
                    ((SELECT string_agg(concat_ws(' ', e.changes->>'title',
                            e.changes->>'summary', e.changes->>'counterparty'), ' ')
                        FROM case_events AS e
                        WHERE e.tenant_id = c.tenant_id AND e.number = c.number), 1)
                ) AS part (text, weight)
            ) AS match
            WHERE (match.words = 0 OR match.score > 0)
            AND (cardinality(CAST(:status AS text[])) = 0
                OR c.state->>'status' = ANY(CAST(:status AS text[])))
            AND (CAST(:kind AS text) IS NULL OR c.state->>'kind' = CAST(:kind AS text))
            AND (CAST(:year AS int) IS NULL
                OR c.state->'financial_year' = to_jsonb(CAST(:year AS int)))
            AND (CAST(:counterparty AS text) IS NULL
                OR lower(c.state->>'counterparty') = lower(CAST(:counterparty AS text)))
            AND (CAST(:account AS int) IS NULL
                OR c.state->'accounts' @> to_jsonb(CAST(:account AS int)))
            AND (CAST(:tag AS text) IS NULL OR c.state->'tags' ? CAST(:tag AS text))
            ORDER BY match.score DESC, c.updated_at DESC, c.number DESC
            LIMIT CAST(:limit AS int)
            """,
            question=question,
            status=[status.value for status in filters.status],
            kind=filters.kind,
            year=filters.financial_year,
            counterparty=filters.counterparty,
            account=filters.account and filters.account.value,
            tag=filters.tag,
            limit=limit,
        )
        return [CaseHit(_case(row), float(row["score"])) for row in found]

    def _create(self, intake: CaseIntake, draft: CaseDraft, by: str) -> Case:
        """Add a case. The lock keeps two sessions from taking the same number."""
        now = datetime.now(UTC)
        self._conn.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "hashtextextended('cases ' || current_setting('app.tenant_id'), 0))"
            )
        )
        number = self._conn.execute(
            text("SELECT coalesce(max(number), 0) + 1 FROM cases")
        ).scalar_one()
        state: dict[str, object] = {f.name: getattr(draft, f.name) for f in fields(draft)}
        state["related"] = ()
        self._conn.execute(
            text(
                "INSERT INTO cases (number, intake_id, state, search_text, updated_at)"
                " VALUES (:number, :intake, CAST(:state AS jsonb), :search_text, :now)"
            ),
            {
                "number": number,
                "intake": intake.id,
                "state": _encode(state),
                "search_text": _search_text(state, _excerpt(intake.text, draft.source_spans), []),
                "now": now,
            },
        )
        self._add_event(number, CaseEvent(CaseEventKind.CREATED, now, by, None, state))
        return self._locked(number)

    def _change(
        self, number: int, by: str, changes: Mapping[str, object], note: str | None = None
    ) -> None:
        """Record what is new as an event, and bring the current state up to date."""
        _require(by, "det saknas vem som gjorde ändringen")
        case = self._locked(number)
        new = {name: value for name, value in changes.items() if getattr(case, name) != value}
        if not new and note is None:
            return
        now = datetime.now(UTC)
        kind = CaseEventKind.CHANGED if note is None else CaseEventKind.NOTE
        with self._conn.begin_nested():
            self._add_event(number, CaseEvent(kind, now, by, note, new))
            self._bring_up_to_date(case, now)

    def _bring_up_to_date(self, case: Case, now: datetime) -> None:
        number = case.number
        events = self.history(number)
        state = state_after(events)
        self._conn.execute(
            text(
                "UPDATE cases SET state = CAST(:state AS jsonb), search_text = :search_text,"
                " updated_at = :now WHERE number = :number"
            ),
            {
                "number": number,
                "state": _encode(state),
                "search_text": _search_text(
                    state, case.excerpt, [event.note for event in events if event.note]
                ),
                "now": now,
            },
        )

    def _add_event(self, number: int, event: CaseEvent) -> None:
        self._conn.execute(
            text(
                'INSERT INTO case_events (number, at, "by", kind, note, changes)'
                " VALUES (:number, :at, :by, :kind, :note, CAST(:changes AS jsonb))"
            ),
            {
                "number": number,
                "at": event.at,
                "by": event.by,
                "kind": event.kind,
                "note": event.note,
                "changes": _encode(event.changes),
            },
        )

    def _locked(self, number: int) -> Case:
        """The case, which no other session can change until this one is done."""
        found = self._select("WHERE c.number = :number FOR UPDATE OF c", number=number)
        if not found:
            raise LookupError(f"ärende {number} finns inte")
        return found[0]

    def _select(self, condition: str, **params: object) -> list[Case]:
        return [_case(row) for row in self._rows("NULL", condition, **params)]

    def _rows(self, columns: str, condition: str, **params: object) -> list[RowMapping]:
        query = text(
            f"SELECT c.*, i.text, i.source_name, {columns} FROM cases AS c"
            " JOIN case_intakes AS i ON i.tenant_id = c.tenant_id AND i.id = c.intake_id"
            f" {condition}"
        )
        return query_all(self._conn, query, **params)


def _case(row: RowMapping) -> Case:
    state: dict[str, Any] = _decode(row["state"])
    return Case(
        **state,
        number=row["number"],
        intake_id=row["intake_id"],
        source_name=row["source_name"],
        excerpt=_excerpt(row["text"], state["source_spans"]),
        updated_at=row["updated_at"],
    )


# How the fields that are not plain JSON are read back.
_DECODERS: dict[str, Callable[[Any], object]] = {
    "source_spans": lambda spans: tuple(Span(*span) for span in spans),
    "status": CaseStatus,
    "kind": CaseKind,
    "accounts": lambda accounts: tuple(AccountNumber(account) for account in accounts),
    "amounts": lambda amounts: tuple(Money(ore) for ore in amounts),
    "voucher_refs": lambda numbers: tuple(VoucherNumber(*number) for number in numbers),
    "tags": tuple,
    "related": tuple,
}


def _encode(state: Mapping[str, object]) -> str:
    return json.dumps(state, default=_encode_value, ensure_ascii=False)


def _encode_value(value: object) -> object:
    match value:
        case Span():
            return [value.start, value.end]
        case AccountNumber():
            return value.value
        case Money():
            return value.ore
        case VoucherNumber():
            return [value.series, value.number]
        case _:
            raise TypeError(f"kan inte sparas: {value!r}")


def _decode(state: Mapping[str, Any]) -> dict[str, object]:
    return {
        name: _DECODERS[name](value) if name in _DECODERS else value
        for name, value in state.items()
    }


def _search_text(state: Mapping[str, object], excerpt: str, notes: Iterable[str]) -> str:
    parts = [state["title"], state["summary"], excerpt, state["counterparty"] or "", *notes]
    return "\n".join(str(part) for part in parts)


def _excerpt(source: str, spans: Iterable[Span]) -> str:
    return "\n".join(source[span.start : span.end] for span in spans)


def _errors(index: int, draft: CaseDraft, source: str) -> list[CaseError]:
    """Everything that is wrong with a draft for a case about ``source``."""
    errors: list[CaseError] = []

    def refuse(code: CaseErrorCode, message: str) -> None:
        errors.append(CaseError(index, code, f"ärende {index + 1}: {message}"))

    if not draft.title.strip():
        refuse(CaseErrorCode.MISSING_TITLE, "rubriken saknas")
    if not draft.source_spans or any(
        not (0 <= span.start < span.end <= len(source) and source[span.start : span.end].strip())
        for span in draft.source_spans
    ):
        refuse(CaseErrorCode.INVALID_SPAN, "källstycket finns inte i texten")
        return errors
    passages = [source[span.start : span.end] for span in draft.source_spans]
    amounts = {ore for passage in passages for ore in _amounts_in(passage)}
    missing = [
        *(f"beloppet {amount}" for amount in draft.amounts if abs(amount.ore) not in amounts),
        *(
            f"kontot {account.value}"
            for account in draft.accounts
            if not _found(
                rf"(?<!\d){_NOT_IN_VOUCHER}{account.value}(?!\d|[.,]\d\d?(?!\d))", passages
            )
        ),
        *(
            f"verifikationen {ref}"
            for ref in draft.voucher_refs
            if not _found(_voucher_pattern(ref), passages)
        ),
    ]
    for what in missing:
        refuse(CaseErrorCode.NOT_IN_SOURCE, f"{what} finns inte i källstycket")
    return errors


def _found(pattern: str, passages: Iterable[str]) -> bool:
    return any(re.search(pattern, passage) for passage in passages)


def _voucher_pattern(ref: VoucherNumber) -> str:
    """``A12``, ``a12``, ``A-12`` or ``A 12``, but not ``a 12``: "i 3 delar" is no voucher."""
    series = re.escape(ref.series)
    return rf"(?<!\w)(?:(?i:{series})-?|{series}[ \u00a0\u202f]){ref.number}(?!\d)"


# The digits do not follow directly on one or two letters that can be a series.
_NOT_IN_VOUCHER = r"(?<!\b[^\W\d_])(?<!\b[A-ZÅÄÖ]{2})"


# Digits, grouped by blanks or full stops or not at all, and at most two decimals.
# The end of a date or a voucher number does not start a group: in ``2025-01-12 500``
# and ``A12 500`` the amount is 500.
_AMOUNT = re.compile(
    r"(?<!\d)((?<!\d-\d\d-)(?<!\b20\d\d-)(?<!\d/)"
    + _NOT_IN_VOUCHER
    + r"[0-9]{1,3}(?:[ .\u00a0\u202f][0-9]{3})+(?![0-9])|[0-9]+)"
    r"(?:[.,]([0-9]{1,2})(?![0-9]))?"
)


def _amounts_in(passage: str) -> set[int]:
    """Every number that can be read as an amount, in öre and without its sign.

    The sign is left out since a text seldom says which side a debt is on.
    """
    return {
        int(re.sub(r"[^0-9]", "", kronor)) * 100 + int((ore or "").ljust(2, "0"))
        for kronor, ore in _AMOUNT.findall(passage)
    }


def _uncovered(source: str, spans: Iterable[Span]) -> tuple[Span, ...]:
    """The gaps between the spans, trimmed. Gaps of only blanks are left out."""
    gaps: list[Span] = []
    position = 0
    for span in [*sorted(spans), Span(len(source), len(source))]:
        gap = source[position : span.start]
        if gap.strip():
            start = position + len(gap) - len(gap.lstrip())
            gaps.append(Span(start, start + len(gap.strip())))
        position = max(position, span.end)
    return tuple(gaps)


def _require(value: str, message: str) -> None:
    if not value.strip():
        raise ValueError(message)
