"""The facts about a company for Claude: ask for them, propose them and approve them.

The endpoints below ``/api/bolagsuppgifter`` do the work with ``ProfileStore``, and the
tools pass on to them. Names are in Swedish without å, ä and ö, as in the other tools.
The organisation number of a sole trader is a personal number. It is never taken from Claude or
shown to Claude, and no error repeats a value.
"""

from __future__ import annotations

from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema
from sqlalchemy import Connection

from my_accountant.api.access import Member, current_member, tenant_connection, tenant_router
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.mcp.server import READS, WRITES, CallId, call_api
from my_accountant.memory.profile import (
    PROFILE_FIELDS,
    CompanyProfile,
    Dated,
    FieldChange,
    ProfileError,
    ProfileErrorCode,
    ProfileStore,
    VatPeriod,
)
from my_accountant.rules.booking import AccountingMethod, Deferral

# --- The facts, as Claude reads and writes them ---

_FORMS = {CompanyForm.AB: "aktiebolag", CompanyForm.EF: "enskild firma"}
_METHODS = {
    AccountingMethod.CASH: "kontantmetoden",
    AccountingMethod.ACCRUAL: "faktureringsmetoden",
}
_VAT_PERIODS = {
    VatPeriod.MONTH: "månad",
    VatPeriod.QUARTER: "kvartal",
    VatPeriod.YEAR: "år",
    VatPeriod.NONE: "inte momsregistrerat",
}
_DEFERRALS = {
    Deferral.NONE: "ingen",
    Deferral.MONTH: "månad",
    Deferral.QUARTER: "kvartal",
    Deferral.YEAR: "år",
}


class Fact(StrEnum):
    """What a fact is called. The names of the members are those of ``PROFILE_FIELDS``."""

    COMPANY_FORM = "bolagsform"
    ORGANISATION_NUMBER = "organisationsnummer"
    YEAR_END_MONTH = "rakenskapsarets_sista_manad"
    ACCOUNTING_METHOD = "bokforingsmetod"
    VAT_PERIOD = "momsperiod"
    BOOKING_DEFERRAL = "senarelaggning"
    NORMAL_TURNOVER = "nettoomsattning"
    IS_EMPLOYER = "arbetsgivare"
    HAS_PRELIMINARY_TAX = "preliminarskatt"
    EU_TRADE = "eu_handel"
    LARGE_TAXPAYER = "over_40_mnkr"
    INDUSTRY = "bransch"
    NOTES = "om_bolaget"

    @property
    def field(self) -> str:
        return self.name.lower()


_BY_FIELD = {fact.field: fact for fact in Fact}
_LABELS: Mapping[Fact, Mapping[Any, str]] = MappingProxyType(
    {
        Fact.COMPANY_FORM: _FORMS,
        Fact.ACCOUNTING_METHOD: _METHODS,
        Fact.VAT_PERIOD: _VAT_PERIODS,
        Fact.BOOKING_DEFERRAL: _DEFERRALS,
    }
)

# From regelverk/foretagsprofil.md. A test compares them.
_QUESTIONS = {
    Fact.COMPANY_FORM: "Är det ett aktiebolag eller en enskild firma?",
    Fact.ORGANISATION_NUMBER: "Vilket organisationsnummer har aktiebolaget?",
    Fact.YEAR_END_MONTH: "Vilken månad slutar räkenskapsåret?",
    Fact.ACCOUNTING_METHOD: "Bokförs fakturor när de betalas (kontantmetoden, CASH) eller när "
    "de kommer in och skickas (faktureringsmetoden, ACCRUAL)?",
    Fact.VAT_PERIOD: "Redovisar bolaget moms varje månad, kvartal eller år, eller är det inte "
    "momsregistrerat?",
    Fact.BOOKING_DEFERRAL: "Vilken senareläggning av bokföringen har bolaget valt: ingen (så "
    "snart det kan ske), efter månaden, efter kvartalet eller efter året?",
    Fact.NORMAL_TURNOVER: "Ungefär hur stor är nettoomsättningen ett normalt år?",
    Fact.IS_EMPLOYER: "Är bolaget registrerat som arbetsgivare hos Skatteverket?",
    Fact.HAS_PRELIMINARY_TAX: "Har Skatteverket beslutat om debiterad preliminärskatt (F-skatt "
    "eller särskild A-skatt) att betala varje månad?",
    Fact.EU_TRADE: "Köper eller säljer bolaget varor som skickas mellan EU-länder, eller "
    "tjänster från eller till företag i andra EU-länder, till exempel molntjänster från Irland?",
    Fact.LARGE_TAXPAYER: "Väntas momsunderlaget för beskattningsåret bli mer än 40 miljoner "
    "kronor, utan inköp från andra EU-länder och import?",
    Fact.INDUSTRY: "Vad gör bolaget?",
    Fact.NOTES: "Finns det något mer som Claude bör veta om bolaget?",
}


NOT_VIA_CLAUDE = "NOT_VIA_CLAUDE"
_ENTERED = "inlagt"
HOW_TO_ENTER = (
    "En enskild firmas nummer är ett personnummer och skrivs aldrig i chatten. Användaren "
    "lägger in det på servern med ./admin nummer. Inga frister behöver det."
)


@dataclass(frozen=True, slots=True)
class FactError:
    code: str
    message: str


class FactsRefused(ValueError):
    """Why the facts are refused, with the name of the fact that Claude knows."""

    def __init__(self, *errors: FactError) -> None:
        super().__init__(". ".join(error.message for error in errors))
        self.errors = errors


def refused(code: str, problem: str, fact: Fact | None = None) -> FactsRefused:
    return FactsRefused(FactError(code, f"{fact}: {problem}" if fact else problem))


@contextmanager
def refusals() -> Generator[None]:
    """Pass on what the profile refuses, by the name of the fact."""
    try:
        yield
    except ProfileError as err:
        fact = _BY_FIELD.get(err.field) if err.field else None
        raise refused(err.code, str(err).removeprefix(f"{err.field}: "), fact) from None


def read_value(fact: Fact, value: object) -> object:
    """The value for the profile, which checks the rest."""
    if fact in _LABELS:
        for code, label in _LABELS[fact].items():
            if value == label:
                return code
        answers = ", ".join(_LABELS[fact].values())
        raise refused(ProfileErrorCode.INVALID_VALUE, f"ska vara något av: {answers}", fact)
    if fact == Fact.NORMAL_TURNOVER:
        try:
            return Money.parse(value if isinstance(value, str) else "")
        except ValueError:
            problem = "ska vara en text med kronor och decimalkomma, t.ex. 900 000,00"
            raise refused(ProfileErrorCode.INVALID_VALUE, problem, fact) from None
    return value


def shown_value(fact: Fact, value: object) -> object:
    if value is None:
        return None
    if fact in _LABELS:
        return _LABELS[fact][value]
    return str(value) if isinstance(value, Money) else value


# --- What Claude sends ---

Reason = Annotated[str, Field(pattern=r"\S", description="Varför, t.ex. Nytt bolag.")]


Value = Annotated[Any, WithJsonSchema({"type": ["string", "integer", "boolean", "null"]})]
VALUE_HELP = (
    "Ett av svaren i svar när uppgiften har sådana. Annars en månad som 1–12, true eller false, "
    "eller en text. Belopp är en text med decimalkomma, t.ex. 900 000,00."
)


class FactInput(BaseModel):
    # An error must not repeat a personal number.
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class FactChange(FactInput):
    """Ett nytt värde för en uppgift."""

    fact: Fact = Field(alias="uppgift")
    value: Value = Field(
        alias="varde", description=f"{VALUE_HELP} null tar bort bransch eller om_bolaget."
    )
    valid_from: date | None = Field(
        None,
        alias="fran",
        description="Första dagen som värdet gäller, för uppgifter med behover_startdatum. "
        "Tidigare värden finns kvar för tiden dessförinnan.",
    )


class ProposalBody(FactInput):
    changes: list[FactChange] = Field(alias="uppgifter", min_length=1)
    reason: Reason = Field(alias="anledning")


# --- Endpoints ---

router = tenant_router("/api/bolagsuppgifter")

Transaction = Annotated[Connection, Depends(tenant_connection)]
CurrentMember = Annotated[Member, Depends(current_member)]


@router.get("")
def show_facts(conn: Transaction) -> dict[str, Any]:
    profile = ProfileStore(conn).current()
    answer = shown_facts(profile)
    missing = [fact for fact in Fact if fact not in answer["uppgifter"]]
    form = profile.company_form if profile else None
    return answer | {"saknas": [question(fact, form) for fact in missing]}


@router.post("/forslag")
def propose_facts(body: ProposalBody, conn: Transaction, member: CurrentMember) -> dict[str, Any]:
    changes = [
        FieldChange(c.fact.field, read_value(c.fact, c.value), c.valid_from) for c in body.changes
    ]
    store = ProfileStore(conn)
    _refuse_personal_number(changes, store.current())
    with refusals():
        proposal = store.propose(changes, body.reason, member.subject)
    return {
        "forslag": str(proposal.id),
        "bygger_pa_version": proposal.based_on,
        "andringar": [
            {
                "uppgift": (fact := _BY_FIELD[change.field]),
                "gammalt": shown_value(fact, change.old),
                "nytt": shown_value(fact, change.new),
                "fran": change.valid_from,
            }
            for change in proposal.changes
        ],
    }


@router.post("/forslag/{proposal_id:uuid}/godkannande")
def approve_facts(proposal_id: UUID, conn: Transaction, member: CurrentMember) -> dict[str, Any]:
    with refusals():
        return shown_facts(ProfileStore(conn).approve(proposal_id, member.subject))


def _refuse_personal_number(changes: Sequence[FieldChange], profile: CompanyProfile | None) -> None:
    """A profile always has a form, so without one the proposal is refused as incomplete."""
    new = {change.field: change.value for change in changes}
    form = profile.company_form if profile else new.get(Fact.COMPANY_FORM.field)
    if Fact.ORGANISATION_NUMBER.field in new and form == CompanyForm.EF:
        raise refused(NOT_VIA_CLAUDE, HOW_TO_ENTER, Fact.ORGANISATION_NUMBER)


def shown_facts(profile: CompanyProfile | None) -> dict[str, Any]:
    """Only what has a value, so that nothing looks like an answer that no one has given."""
    values = {fact: getattr(profile, fact.field) for fact in Fact} if profile else {}
    if profile and profile.company_form == CompanyForm.EF and profile.organisation_number:
        values[Fact.ORGANISATION_NUMBER] = _ENTERED
    return {
        "version": profile.version if profile else 0,
        "uppgifter": {
            fact: _timeline(fact, value)
            if PROFILE_FIELDS[fact.field].changes_over_time
            else shown_value(fact, value)
            for fact, value in values.items()
            if value is not None
        },
    }


def _timeline(fact: Fact, values: Sequence[Dated[object]]) -> list[dict[str, object]]:
    return [{"fran": dated.valid_from, "varde": shown_value(fact, dated.value)} for dated in values]


def question(fact: Fact, form: CompanyForm | None) -> dict[str, object]:
    kind = PROFILE_FIELDS[fact.field]
    asked: dict[str, object] = {
        "uppgift": fact,
        "fraga": _QUESTIONS[fact],
        "obligatorisk": kind.mandatory,
        "svar": list(_LABELS[fact].values()) if fact in _LABELS else None,
        "behover_startdatum": kind.changes_over_time,
    }
    if fact == Fact.ORGANISATION_NUMBER and form == CompanyForm.EF:
        return asked | {"fraga": None, "laggs_in": HOW_TO_ENTER}
    return asked


# --- Tools ---


def register(server: MCPServer) -> None:
    """Add the tools for the facts about the company."""
    server.add_tool(show_facts_tool, name="visa_bolagsuppgifter", annotations=READS)
    server.add_tool(propose_facts_tool, name="foresla_bolagsuppgifter", annotations=WRITES)
    server.add_tool(approve_facts_tool, name="godkann_bolagsuppgifter", annotations=WRITES)


async def show_facts_tool(ctx: Context) -> dict[str, Any]:
    """Vad appen vet om bolaget, till exempel momsperiod och räkenskapsår, och vad som saknas.

    Uppgifterna styr vilka frister bolaget har. Börja här med ett nytt bolag, även innan
    det är kopplat till Fortnox: ställ frågorna i saknas, gärna flera åt gången, och visa
    svar när det finns. Det som inte är obligatoriskt får hoppas över. En uppgift som
    ändras över tiden är en lista där varje värde gäller från dagen i fran.

    Fråga aldrig efter ett personnummer. En enskild firmas organisationsnummer är ett
    personnummer och läggs in på servern, som laggs_in säger.
    """
    return await call_api(ctx, "GET", "/bolagsuppgifter")


async def propose_facts_tool(
    ctx: Context,
    uppgifter: list[FactChange],
    anledning: Reason,
    anrop_id: CallId,
) -> dict[str, Any]:
    """Föreslå bolagets uppgifter, eller en ändring av dem. Inget gäller ännu.

    Skicka bara det som användaren har sagt: gissa aldrig, och fråga om något är oklart.
    Skicka aldrig ett personnummer: en enskild firmas nummer läggs in på servern.
    Ett nytt bolag behöver alla obligatoriska uppgifter i samma förslag. Fråga från vilken
    dag de gäller. Den ska ligga så långt bak som kalendern ska kunna räkna.
    Visa sedan andringar som en tabell: | Uppgift | Gammalt | Nytt | Från |
    Fråga om det stämmer innan du använder godkann_bolagsuppgifter.
    """
    body = ProposalBody(uppgifter=uppgifter, anledning=anledning)
    json = body.model_dump(mode="json", by_alias=True)
    return await call_api(ctx, "POST", "/bolagsuppgifter/forslag", json=json, call_id=anrop_id)


async def approve_facts_tool(ctx: Context, forslag: UUID, anrop_id: CallId) -> dict[str, Any]:
    """Låt ett förslag på bolagets uppgifter gälla.

    Använd det först när användaren har sett förslagets ändringar och sagt ja. Har
    uppgifterna ändrats sedan förslaget gjordes: gör ett nytt förslag och visa det.
    """
    path = f"/bolagsuppgifter/forslag/{forslag}/godkannande"
    return await call_api(ctx, "POST", path, call_id=anrop_id)
