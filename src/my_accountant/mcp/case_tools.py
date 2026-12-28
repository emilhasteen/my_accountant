"""The case bank for Claude: hand in a text, split it into cases, find them and go on.

The endpoints below ``/api/arenden`` do the work, and the tools pass on to them.
Names are in Swedish without å, ä and ö, which the Claude API does not accept in
the name of a parameter.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self, cast
from uuid import UUID

from fastapi import Depends, Query
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    PlainValidator,
    WithJsonSchema,
    model_validator,
)
from sqlalchemy import Connection

from my_accountant.api.access import Member, current_member, tenant_connection, tenant_router
from my_accountant.api.errors import ApiError
from my_accountant.db.numbers import VoucherNumber
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.mcp.server import READS, WRITES, CallId, call_api
from my_accountant.memory.cases import (
    Case,
    CaseBank,
    CaseChanges,
    CaseDraft,
    CaseEvent,
    CaseEventKind,
    CaseFilters,
    CaseKind,
    CaseStatus,
    CaseVersion,
    Span,
)

MAX_HITS = 10
MAX_LISTED = 100

# --- Values, as Claude reads and writes them ---

_KINDS = {
    CaseKind.UNEXPLAINED_ITEM: "oklar post",
    CaseKind.MISSING_DOCUMENT: "underlag saknas",
    CaseKind.CORRECTION: "ska rättas",
    CaseKind.QUESTION: "fråga till revisor eller myndighet",
    CaseKind.TASK: "att göra",
    CaseKind.OTHER: "övrigt",
}
_STATUSES = {status: status.label for status in CaseStatus}
_EVENTS = {
    CaseEventKind.CREATED: "skapat",
    CaseEventKind.CHANGED: "ändrat",
    CaseEventKind.NOTE: "anteckning",
}

# What the fields of a case are called. ``source_spans`` is left out: the text says more.
_NAMES = {
    "title": "titel",
    "summary": "sammanfattning",
    "status": "status",
    "kind": "typ",
    "financial_year": "rakenskapsar",
    "counterparty": "motpart",
    "accounts": "konton",
    "amounts": "belopp",
    "voucher_refs": "verifikationer",
    "tags": "taggar",
    "next_step": "nasta_steg",
    "related": "kopplade",
}


def _shown(value: object) -> object:
    match value:
        case CaseStatus():
            return _STATUSES[value]
        case CaseKind():
            return _KINDS[value]
        case AccountNumber():
            return str(value.value)
        case Money() | VoucherNumber():
            return str(value)
        case tuple():
            return [_shown(item) for item in cast("tuple[object, ...]", value)]
        case _:
            return value


def _one_of[T](labels: Mapping[T, str]) -> Callable[[object], T]:
    values = {label: value for value, label in labels.items()}

    def read(label: object) -> T:
        if not isinstance(label, str) or label not in values:
            raise ValueError(f"ska vara något av: {', '.join(values)}")
        return values[label]

    return read


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("får inte vara tomt")
    return value


_AsText = PlainSerializer(_shown)
type _Schema = dict[str, Any]
_STATUS_SCHEMA: _Schema = {"type": "string", "enum": list(_STATUSES.values())}
_KIND_SCHEMA: _Schema = {"type": "string", "enum": list(_KINDS.values())}
_ACCOUNT_SCHEMA: _Schema = {"type": "string", "description": "Fyra siffror, t.ex. 2440."}
_AMOUNT_SCHEMA: _Schema = {
    "type": "string",
    "description": "Kronor med decimalkomma och utan enhet, t.ex. 1 234,50.",
}
_VOUCHER_SCHEMA: _Schema = {
    "type": "string",
    "description": "Serie och nummer i Fortnox, t.ex. A12. Gäller ärendets räkenskapsår.",
}

Text = Annotated[str, AfterValidator(_not_blank)]
Status = Annotated[
    CaseStatus, PlainValidator(_one_of(_STATUSES)), _AsText, WithJsonSchema(_STATUS_SCHEMA)
]
Kind = Annotated[CaseKind, PlainValidator(_one_of(_KINDS)), _AsText, WithJsonSchema(_KIND_SCHEMA)]
Account = Annotated[
    AccountNumber,
    PlainValidator(lambda value: AccountNumber.parse(str(value))),
    _AsText,
    WithJsonSchema(_ACCOUNT_SCHEMA),
]
Amount = Annotated[
    Money,
    PlainValidator(lambda value: Money.parse(str(value))),
    _AsText,
    WithJsonSchema(_AMOUNT_SCHEMA),
]
Voucher = Annotated[
    VoucherNumber,
    PlainValidator(lambda value: VoucherNumber.parse(str(value))),
    _AsText,
    WithJsonSchema(_VOUCHER_SCHEMA),
]
Year = Annotated[
    int,
    Field(ge=1900, le=2200, description="Kalenderåret då räkenskapsåret slutar: 2025/26 är 2026."),
]
Number = Annotated[int, Field(ge=1, le=2**31 - 1, description="Ärendets nummer.")]
Version = Annotated[int, Field(ge=1, description="Visa ärendet som det var i den versionen.")]

# --- What Claude sends ---


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")

    def sent(self) -> dict[str, Any]:
        """As JSON for the API, with only what has a value."""
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class Passage(_Input):
    """Ett stycke i texten, utpekat med ordagranna citat."""

    start: Text = Field(
        alias="fran",
        description="De första orden i stycket, eller hela stycket om det är kort. Citatet får "
        "bara finnas på ett ställe i texten: ta med fler ord om det behövs.",
    )
    end: Text | None = Field(
        None,
        alias="till",
        description="De sista orden i stycket. De får också bara finnas på ett ställe.",
    )


class Draft(_Input):
    """Ett ärende. Lämna tomt det som texten inte säger: gissa aldrig."""

    title: Text = Field(alias="titel")
    passages: list[Passage] = Field(alias="kallstycken", min_length=1)
    summary: str = Field("", alias="sammanfattning")
    status: Status = Field(CaseStatus.OPEN, json_schema_extra={"default": "öppet"})
    kind: Kind = Field(CaseKind.OTHER, alias="typ", json_schema_extra={"default": "övrigt"})
    financial_year: Year | None = Field(None, alias="rakenskapsar")
    counterparty: Text | None = Field(None, alias="motpart")
    accounts: tuple[Account, ...] = Field((), alias="konton")
    amounts: tuple[Amount, ...] = Field((), alias="belopp")
    voucher_refs: tuple[Voucher, ...] = Field((), alias="verifikationer")
    tags: tuple[Text, ...] = Field((), alias="taggar")
    next_step: Text | None = Field(None, alias="nasta_steg")

    def located(self, spans: tuple[Span, ...]) -> CaseDraft:
        return CaseDraft(
            self.title,
            spans,
            self.summary,
            self.status,
            self.kind,
            self.financial_year,
            self.counterparty,
            self.accounts,
            self.amounts,
            self.voucher_refs,
            self.tags,
            self.next_step,
        )


class Changes(_Input):
    """Nya värden. Det som inte anges är oförändrat.

    Ett nytt värde ersätter hela det gamla, även en lista: ta med det som fortfarande gäller.
    """

    title: Text | None = Field(None, alias="titel")
    summary: str | None = Field(None, alias="sammanfattning")
    status: Status | None = None
    kind: Kind | None = Field(None, alias="typ")
    financial_year: Year | None = Field(None, alias="rakenskapsar")
    counterparty: Text | None = Field(None, alias="motpart")
    accounts: tuple[Account, ...] | None = Field(None, alias="konton")
    amounts: tuple[Amount, ...] | None = Field(None, alias="belopp")
    voucher_refs: tuple[Voucher, ...] | None = Field(None, alias="verifikationer")
    tags: tuple[Text, ...] | None = Field(None, alias="taggar")
    next_step: Text | None = Field(None, alias="nasta_steg")
    clear: tuple[Literal["rakenskapsar", "motpart", "nasta_steg"], ...] = Field(
        (), alias="rensa", description="Uppgifter som ska bli tomma."
    )

    def values(self) -> CaseChanges:
        changes = CaseChanges()
        for name in CaseChanges.__annotations__:
            value = getattr(self, name)
            if value is not None or _NAMES[name] in self.clear:
                changes[name] = value
        return changes


class Filters(_Input):
    """Bara ärenden där allt som anges stämmer."""

    status: list[Status] = []
    kind: Kind | None = Field(None, alias="typ")
    financial_year: Year | None = Field(None, alias="rakenskapsar")
    counterparty: str | None = Field(None, alias="motpart")
    account: Account | None = Field(None, alias="konto")
    tag: str | None = Field(None, alias="tagg")


class IntakeBody(_Input):
    text: Text
    source_name: Text | None = Field(None, alias="filnamn")


class SplitBody(_Input):
    cases: list[Draft] = Field(alias="arenden", min_length=1)


class SearchQuery(Filters):
    question: str = Field("", alias="fraga")


class EditBody(_Input):
    note: Text | None = Field(None, alias="anteckning")
    changes: Changes | None = Field(None, alias="andringar")

    @model_validator(mode="after")
    def _not_empty(self) -> Self:
        if self.note is None and not self.values():
            raise ValueError("ange en anteckning eller något att ändra")
        return self

    def values(self) -> CaseChanges:
        return self.changes.values() if self.changes else CaseChanges()


class LinkBody(_Input):
    other: Number = Field(alias="annat_nummer")


# --- Quotes ---


class QuoteErrorCode(StrEnum):
    QUOTE_NOT_FOUND = "QUOTE_NOT_FOUND"
    QUOTE_AMBIGUOUS = "QUOTE_AMBIGUOUS"


@dataclass(frozen=True, slots=True)
class QuoteError:
    code: QuoteErrorCode
    message: str


class InvalidQuotes(ValueError):
    """At least one quote does not point out a passage, so no case was created."""

    def __init__(self, errors: Sequence[QuoteError]) -> None:
        super().__init__("; ".join(error.message for error in errors))
        self.errors = tuple(errors)


def _locate(source: str, drafts: Sequence[Draft]) -> list[CaseDraft]:
    """The drafts with their passages as positions in ``source``."""
    errors: list[QuoteError] = []
    located: list[CaseDraft] = []
    for index, draft in enumerate(drafts, 1):
        spans: list[Span] = []
        for passage in draft.passages:
            found = _span(source, passage)
            if isinstance(found, Span):
                spans.append(found)
            else:
                errors.append(QuoteError(found.code, f"ärende {index}: {found.message}"))
        located.append(draft.located(tuple(spans)))
    if errors:
        raise InvalidQuotes(errors)
    return located


def _span(source: str, passage: Passage) -> Span | QuoteError:
    start = _find(source, passage.start, "fran")
    if passage.end is None or isinstance(start, QuoteError):
        return start
    end = _find(source, passage.end, "till")
    if isinstance(end, QuoteError):
        return end
    if end.start < start.start or end.end < start.end:
        return QuoteError(
            QuoteErrorCode.QUOTE_NOT_FOUND, "citatet i till finns inte efter citatet i fran"
        )
    return Span(start.start, end.end)


def _find(source: str, quote: str, field: str) -> Span | QuoteError:
    """The only place where ``quote`` stands, whatever blanks there are between the words.

    A quote does not begin or end inside a word or a number, so "500 kr" is not
    found in "1500 kr" or "1 500 kr". Otherwise the amount of a case could be wrong.
    """
    pattern = r"\s+".join(re.escape(word) for word in quote.split())
    if re.match(r"\s*\w", quote):
        pattern = r"(?<!\w)" + pattern
    if re.search(r"\w\s*$", quote):
        pattern += r"(?!\w)"
    if re.match(r"\s*\d", quote):
        pattern = r"(?<!\d[.,])" + pattern
    if re.match(r"\s*\d{3}(?!\d)", quote):
        pattern = r"(?<!\d[ \u00a0\u202f])" + pattern
    if re.search(r"\d\s*$", quote):
        pattern += r"(?![.,]\d)"
    if re.search(r"(?<!\d)\d{1,3}\s*$", quote):
        pattern += r"(?![ \u00a0\u202f]\d{3}(?!\d))"
    # Looking ahead finds places that overlap, too.
    places = list(re.finditer(f"(?=({pattern}))", source))
    match places:
        case []:
            return QuoteError(
                QuoteErrorCode.QUOTE_NOT_FOUND,
                f"citatet i {field} finns inte i texten, eller börjar eller slutar mitt i ett tal",
            )
        case [place]:
            return Span(place.start(1), place.end(1))
        case _:
            return QuoteError(
                QuoteErrorCode.QUOTE_AMBIGUOUS,
                f"citatet i {field} finns på {len(places)} ställen, ta med fler ord",
            )


# --- Endpoints ---

router = tenant_router("/api/arenden")

Transaction = Annotated[Connection, Depends(tenant_connection)]
CurrentMember = Annotated[Member, Depends(current_member)]


@router.post("/texter")
def add_text(body: IntakeBody, conn: Transaction, member: CurrentMember) -> dict[str, Any]:
    intake = CaseBank(conn).add_intake(body.text, member.subject, body.source_name)
    return {"text_id": str(intake.id)}


@router.post("/texter/{text_id:uuid}/uppdelning")
def split_text(
    text_id: UUID, body: SplitBody, conn: Transaction, member: CurrentMember
) -> dict[str, Any]:
    bank = CaseBank(conn)
    intake = bank.intake(text_id)
    if intake is None:
        raise LookupError(f"texten {text_id} finns inte")
    result = bank.split(intake, _locate(intake.text, body.cases), member.subject)
    return {
        "arenden": [_case(case) for case in result.cases],
        "otackt_kalltext": [intake.text[span.start : span.end] for span in result.uncovered],
    }


@router.get("")
def search_cases(query: Annotated[SearchQuery, Query()], conn: Transaction) -> dict[str, Any]:
    searching = bool(query.question.strip())
    status = tuple(query.status)
    if not status and not searching:
        status = (CaseStatus.OPEN, CaseStatus.WAITING)
    filters = CaseFilters(
        status, query.kind, query.financial_year, query.counterparty, query.account, query.tag
    )
    hits = CaseBank(conn).search(query.question, filters)
    return {
        "traffar": [
            _row(hit.case) | ({"kalltext": hit.case.excerpt} if searching else {})
            for hit in hits[: MAX_HITS if searching else MAX_LISTED]
        ],
        "antal": len(hits),
    }


@router.get("/{number:int}")
def show_case(number: Number, conn: Transaction, version: Version | None = None) -> dict[str, Any]:
    bank = CaseBank(conn)
    versions = bank.versions(number)
    if not versions:
        raise LookupError(f"ärende {number} finns inte")
    shown = len(versions) if version is None else version
    case = bank.at_version(number, shown)
    if case is None:
        raise LookupError(f"ärende {number} har ingen version {version}")
    return _case(case) | {
        "version": shown,
        "senaste_version": len(versions),
        "historik": _history(versions[:shown]),
    }


@router.patch("/{number:int}")
def edit_case(
    number: Number, body: EditBody, conn: Transaction, member: CurrentMember
) -> dict[str, Any]:
    bank = CaseBank(conn)
    bank.update(number, member.subject, **body.values())
    if body.note is not None:
        bank.add_note(number, body.note, member.subject)
    return _case(_existing(bank, number))


@router.post("/{number:int}/kopplingar")
def link_cases(
    number: Number, body: LinkBody, conn: Transaction, member: CurrentMember
) -> dict[str, Any]:
    if number == body.other:
        raise ApiError(422, "SAME_CASE", "ett ärende kan inte kopplas till sig självt")
    bank = CaseBank(conn)
    bank.link(number, body.other, member.subject)
    return {"arenden": [_case(_existing(bank, each)) for each in (number, body.other)]}


def _existing(bank: CaseBank, number: int) -> Case:
    case = bank.get(number)
    if case is None:
        raise LookupError(f"ärende {number} finns inte")
    return case


def _row(case: Case) -> dict[str, Any]:
    """What a list of cases needs to say about one."""
    names = ("title", "status", "kind", "summary", "next_step")
    return {"nummer": case.number} | {_NAMES[name]: _shown(getattr(case, name)) for name in names}


def _case(case: Case) -> dict[str, Any]:
    """A case. What comes from the source text is in ``kalltext`` and nowhere else."""
    return {
        "nummer": case.number,
        **{shown: _shown(getattr(case, name)) for name, shown in _NAMES.items()},
        "andrat": _time(case.updated_at),
        "filnamn": case.source_name,
        "kalltext": case.excerpt,
    }


def _history(versions: Sequence[CaseVersion]) -> list[dict[str, Any]]:
    """What happened in each version, with the values that were replaced."""
    states: list[Mapping[str, object]] = [{}, *(version.state for version in versions)]
    return [
        {"version": version.number, **_event(version.event, before)}
        for version, before in zip(versions, states, strict=False)
    ]


def _event(event: CaseEvent, before: Mapping[str, object]) -> dict[str, Any]:
    replaced = {name: before[name] for name in event.changes if name in before}
    return {
        "handelse": _EVENTS[event.kind],
        "nar": _time(event.at),
        "vem": event.by,
        "anteckning": event.note,
        "tidigare": _named(replaced),
        "andringar": _named(event.changes),
    }


def _named(values: Mapping[str, object]) -> dict[str, Any]:
    return {_NAMES[name]: _shown(value) for name, value in values.items() if name in _NAMES}


def _time(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


# --- Tools ---


def register(server: MCPServer) -> None:
    """Add the tools of the case bank."""
    server.add_tool(add_text_tool, name="lagg_in_text", annotations=WRITES)
    server.add_tool(split_text_tool, name="dela_upp", annotations=WRITES)
    server.add_tool(search_cases_tool, name="sok_arenden", annotations=READS)
    server.add_tool(show_case_tool, name="visa_arende", annotations=READS)
    server.add_tool(edit_case_tool, name="uppdatera_arende", annotations=WRITES)
    server.add_tool(link_cases_tool, name="koppla_arenden", annotations=WRITES)


async def add_text_tool(
    ctx: Context,
    text: Annotated[Text, Field(description="Hela texten, ordagrant.")],
    anrop_id: CallId,
    filnamn: Annotated[
        Text | None, Field(description="Filens namn, om du har läst texten ur en fil.")
    ] = None,
) -> dict[str, Any]:
    """Spara en text med utestående detaljer i ärendebanken, innan den delas upp i ärenden.

    Gör det först, så att inget går förlorat. Läs själv ut texten ur en PDF eller
    Excelfil och skicka den. Svaret har text_id, som dela_upp behöver.
    Verkar en del av texten gälla ett annat bolag: säg det till användaren.
    """
    body = IntakeBody(text=text, filnamn=filnamn)
    return await call_api(ctx, "POST", "/arenden/texter", json=body.sent(), call_id=anrop_id)


async def split_text_tool(
    ctx: Context, text_id: UUID, arenden: list[Draft], anrop_id: CallId
) -> dict[str, Any]:
    """Skapa ärenden ur en sparad text, ett per sak att reda ut.

    Sök först med sok_arenden. Finns ärendet redan: lägg till en anteckning med
    uppdatera_arende i stället. Belopp, konton och verifikationer måste stå i ärendets
    källstycke. Är något fel skapas inget ärende, och du kan försöka igen med nytt
    anrop_id. Ärendena sparas direkt och går att ändra efteråt.
    Visa alltid användaren det som står i otackt_kalltext: det hör inte till något ärende.
    """
    json = {"arenden": [draft.sent() for draft in arenden]}
    path = f"/arenden/texter/{text_id}/uppdelning"
    return await call_api(ctx, "POST", path, json=json, call_id=anrop_id)


async def search_cases_tool(
    ctx: Context, fraga: str = "", filter: Filters | None = None
) -> dict[str, Any]:
    """Lista ärenden, eller sök efter dem med en fråga.

    Utan fråga listas öppna och väntande ärenden, senast ändrade först. Med fråga kommer
    de tio bästa träffarna, även de som är klara. antal är alla som passar.
    En träff kan bero på äldre text som har ersatts: den finns i ärendets historik.

    Visa svaret som en tabell och inget mer, med högst tio ord i varje cell:
    | Nr | Ärende | Status | Nästa steg |
    Korta själv ner långa titlar och steg, men behåll belopp och konton som de står.
    Gäller frågan ett enda ärende och flera passar: fråga vilket användaren menar.
    """
    params = {"fraga": fraga} | (filter.sent() if filter else {})
    return await call_api(ctx, "GET", "/arenden", params=params)


async def show_case_tool(
    ctx: Context, nummer: Number, version: Version | None = None
) -> dict[str, Any]:
    """Hämta allt om ett ärende, med källtext och hela historiken från att det skapades.

    Varje ändring är en egen version: tidigare är det som ersattes och andringar det nya.
    Läs hela historiken innan du svarar, så att du vet hur ärendet har kommit hit.
    Ange version för att se ärendet som det var då.

    Visa det kort: status, läget i högst två meningar och nästa steg. Ta med källtext,
    historik och övriga uppgifter bara när användaren ber om dem. Visa då historiken som en
    tabell med alla versioner, äldst först: | Version | När | Vem | Vad som hände |
    """
    params: dict[str, str | int | list[str]] = {} if version is None else {"version": version}
    return await call_api(ctx, "GET", f"/arenden/{nummer}", params=params)


async def edit_case_tool(
    ctx: Context,
    nummer: Number,
    anrop_id: CallId,
    anteckning: Text | None = None,
    andringar: Changes | None = None,
) -> dict[str, Any]:
    """Arbeta vidare med ett ärende: lägg till en anteckning, ändra uppgifter eller båda.

    Ny information läggs till. Skriv det som kommer fram som en anteckning, med
    användarens uppgifter fullständiga, så att arbetet kan fortsätta i en annan chatt.
    Ersätter du en uppgift: ta med allt i den som fortfarande gäller.
    Varje ändring blir en ny version med tidpunkt. Inget kan tas bort ur ett ärende, så ber
    användaren om det: säg att det gamla finns kvar i historiken.
    """
    json = {"anteckning": anteckning, "andringar": andringar.sent() if andringar else None}
    return await call_api(ctx, "PATCH", f"/arenden/{nummer}", json=json, call_id=anrop_id)


async def link_cases_tool(
    ctx: Context, nummer: Number, annat_nummer: Number, anrop_id: CallId
) -> dict[str, Any]:
    """Koppla ihop två ärenden som hör ihop. Kopplingen syns i båda."""
    json = {"annat_nummer": annat_nummer}
    path = f"/arenden/{nummer}/kopplingar"
    return await call_api(ctx, "POST", path, json=json, call_id=anrop_id)
