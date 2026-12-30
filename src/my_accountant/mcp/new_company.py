"""A new company with its first manager (ADR 0017), and its facts when they are known (ADR 0019).

The address is added at the login service first and the company in the database last, so a
company never exists that no one can log in to. The id of the company follows from the user
and the id of the call. The same call sent again therefore goes on where it ended.

``Creator.try_out`` changes nothing. It shows every fact and asks for what is missing. Two facts
may follow from others there. ``Creator.create`` never fills in anything, since whoever approves
the facts may then not have seen it. The company and its facts are saved together or not at all.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4, uuid5

from anyio import Lock
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, Field
from sqlalchemy import Connection, text

from my_accountant.api.access import Access
from my_accountant.api.config import CreationSettings
from my_accountant.api.errors import ApiError
from my_accountant.api.idempotency import Attempt
from my_accountant.api.login_service import Auth0
from my_accountant.db.rows import query_all
from my_accountant.db.session import tenant_session
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.mcp.calendar_tools import (
    YEARS_AHEAD,
    CalendarRefused,
    CompanyCalendar,
    Status,
    shown_row,
)
from my_accountant.mcp.onboarding_tools import (
    HOW_TO_ENTER,
    NOT_VIA_CLAUDE,
    VALUE_HELP,
    Fact,
    FactError,
    FactInput,
    FactsRefused,
    Value,
    question,
    read_value,
    shown_facts,
    shown_value,
)
from my_accountant.memory.profile import (
    PROFILE_FIELDS,
    CompanyProfile,
    FieldChange,
    ProfileErrorCode,
    ProfileStore,
)
from my_accountant.rules.package import RuleError

ONE_AT_A_TIME = Lock()

_COMPANIES = UUID("5a0f4a3e-5f0b-4a5e-9c53-0d0a3b6f7c11")
_NEXT_STEPS = (
    "Öppna Customize > Connectors i Claude och lägg till en egen anslutning med adressen.",
    "Logga in som vanligt.",
    "Slå på den nya anslutningen i en ny chatt och be Claude visa bolagets uppgifter"
    " (visa_bolagsuppgifter). Då kommer frågorna om momsperiod, räkenskapsår och annat.",
)
_NEXT_STEPS_WITH_FACTS = (
    "Fristerna syns redan i Alla bolag. Inget mer behövs för dem.",
    "När bolagets bokföring eller ärenden ska hanteras: öppna Customize > Connectors i Claude,"
    " lägg till en egen anslutning med adressen och logga in som vanligt.",
)

_START = "fran"
_NEAREST = 5
_FAR_BELOW_THE_LIMIT = Money.parse("20 000 000,00")


def _tidy(name: str) -> str:
    if not name.strip() or not name.isprintable():
        raise ValueError("bolaget behöver ett namn på en rad")
    return " ".join(name.split())


Name = Annotated[str, Field(max_length=200, description="Bolagets namn."), AfterValidator(_tidy)]


class GivenFact(FactInput):
    """En uppgift om det nya bolaget."""

    fact: Fact = Field(alias="uppgift")
    value: Value = Field(
        alias="varde", description=f"{VALUE_HELP} null hoppar över en uppgift som är frivillig."
    )


Start = Annotated[
    date | None,
    Field(description="Första dagen som alla uppgifterna gäller. Kalendern räknar från den."),
]
Facts = Annotated[list[GivenFact] | None, Field(description="Det som användaren har svarat.")]


class NewCompany(FactInput):
    name: Name = Field(alias="namn")
    start: Start = Field(None, alias="fran")
    facts: Facts = Field(None, alias="uppgifter")

    @property
    def has_facts(self) -> bool:
        return self.start is not None or self.facts is not None


# --- The facts ---


@dataclass(slots=True)
class _Review:
    """What has been answered, what is wrong with it and what is left to ask."""

    start: date | None
    values: dict[Fact, object] = field(default_factory=lambda: {})
    skipped: set[Fact] = field(default_factory=lambda: set())
    errors: dict[str, FactError] = field(default_factory=lambda: {})
    reasons: dict[Fact, str] = field(default_factory=lambda: {})
    """Why a value follows from the others. The other values are answers."""

    @classmethod
    def of(cls, start: date | None, given: Sequence[GivenFact]) -> _Review:
        review = cls(start)
        for one in given:
            review._add(one.fact, one.value)
        form = review.form
        number = Fact.ORGANISATION_NUMBER
        if any(one.fact == number and one.value is not None for one in given) and (
            form != CompanyForm.AB
        ):
            review._refuse(number, HOW_TO_ENTER, NOT_VIA_CLAUDE)
        month = review.values.get(Fact.YEAR_END_MONTH, 12)
        if form == CompanyForm.EF and month != 12:
            review._refuse(Fact.YEAR_END_MONTH, _CALENDAR_YEAR)
        return review

    @property
    def form(self) -> object:
        return self.values.get(Fact.COMPANY_FORM)

    def _add(self, fact: Fact, value: object) -> None:
        kind = PROFILE_FIELDS[fact.field]
        if fact in self.values or fact in self.skipped or fact in self.errors:
            self._refuse(fact, "har fått två värden")
        elif value is None and not kind.mandatory:
            self.skipped.add(fact)
        else:
            try:
                self.values[fact] = kind.check(read_value(fact, value))
            except FactsRefused as err:
                self.errors[fact] = err.errors[0]
            except ValueError as err:
                self._refuse(fact, str(err))
            else:
                if "\0" in str(value):
                    self._refuse(fact, "har ett tecken som inte går att spara")

    def refuse_after(self, last: date) -> None:
        """Refuse a first day that the calendar does not reach."""
        if self.start and self.start > last:
            self.start = None
            self._refuse(_START, f"kalendern räcker bara till och med {last}")

    def add(self, errors: Sequence[FactError]) -> None:
        """Refuse what the calendar cannot use. A message starts with the name of the fact."""
        for error in errors:
            name = error.message.partition(": ")[0]
            self.errors[name] = error
            if name in self.values:
                del self.values[Fact(name)]

    def _refuse(self, fact: str, problem: str, code: str = ProfileErrorCode.INVALID_VALUE) -> None:
        if fact in self.values:
            del self.values[Fact(fact)]
        self.errors[fact] = FactError(code, f"{fact}: {problem}")

    def derive(self) -> None:
        """Add what follows from the answers, unless there is an answer."""
        if self.form == CompanyForm.EF:
            self._follows(Fact.YEAR_END_MONTH, 12, _CALENDAR_YEAR)
        turnover = self.values.get(Fact.NORMAL_TURNOVER)
        if isinstance(turnover, Money) and turnover.ore <= _FAR_BELOW_THE_LIMIT.ore:
            reason = f"en nettoomsättning på {turnover} kr är långt under 40 miljoner"
            self._follows(Fact.LARGE_TAXPAYER, False, reason)

    def _follows(self, fact: Fact, value: object, reason: str) -> None:
        if fact not in self.values and fact not in self.errors:
            self.values[fact] = value
            self.reasons[fact] = reason

    def unanswered(self) -> list[Fact]:
        return [fact for fact in Fact if fact not in self.values and fact not in self.skipped]

    def changes(self) -> list[FieldChange]:
        """A complete first profile, or every reason why it is not."""
        missing = [
            fact
            for fact in self.unanswered()
            if PROFILE_FIELDS[fact.field].mandatory and fact not in self.errors
        ]
        names = [*missing, *([] if self.start or _START in self.errors else [_START])]
        problems = [
            FactError(ProfileErrorCode.INCOMPLETE_PROFILE, f"{name}: uppgiften saknas")
            for name in names
        ]
        if problems or self.errors:
            raise FactsRefused(*self.errors.values(), *problems)
        return [
            FieldChange(fact.field, value, self._first_day(fact))
            for fact, value in self.values.items()
        ]

    def is_complete(self) -> bool:
        asked = (PROFILE_FIELDS[fact.field].mandatory for fact in self.unanswered())
        return self.start is not None and not self.errors and not any(asked)

    def _first_day(self, fact: Fact) -> date | None:
        return self.start if PROFILE_FIELDS[fact.field].changes_over_time else None

    def shown(self) -> dict[str, Any]:
        form = self.form if isinstance(self.form, CompanyForm) else None
        rows: list[dict[str, Any]] = []
        for fact in Fact:
            if fact not in self.values:
                continue
            row = {"uppgift": fact, "varde": shown_value(fact, self.values[fact])}
            if PROFILE_FIELDS[fact.field].changes_over_time:
                row["fran"] = self.start
            reason = self.reasons.get(fact)
            source = {"kommer_fran": "följer av", "skal": reason} if reason else _ANSWERED
            rows.append(row | source)
        questions = [
            question(fact, form)
            for fact in self.unanswered()
            # Without the form, someone could answer with a personal number.
            if fact != Fact.ORGANISATION_NUMBER or form == CompanyForm.AB
        ]
        return {
            "uppgifter": rows,
            "fragor": questions if self.start else [_START_QUESTION, *questions],
            "fel": [
                {"uppgift": fact, "fel": error.message.removeprefix(f"{fact}: ")}
                for fact, error in self.errors.items()
            ],
            "senare": [HOW_TO_ENTER] if form == CompanyForm.EF else [],
        }


_ANSWERED = {"kommer_fran": "svar"}
_CALENDAR_YEAR = "en enskild firma har kalenderår som räkenskapsår (BFL 3 kap. 1 §)"
_START_QUESTION = {
    "uppgift": _START,
    "fraga": "Från vilken dag gäller uppgifterna? Kalendern räknar fristerna från den dagen.",
    "obligatorisk": True,
    "svar": None,
    "behover_startdatum": False,
}


# --- The company ---


def settings() -> CreationSettings:
    return CreationSettings.from_env(os.environ)


class _Undo(Exception):
    """Undoes a transaction that was only a try."""


@dataclass(frozen=True, slots=True)
class Creator:
    """A user who wants a new company."""

    access: Access
    settings: CreationSettings
    subject: str
    now: datetime

    def try_out(self, wanted: NewCompany) -> dict[str, Any]:
        """The facts so far and every question that is left. Nothing is changed."""
        self._require_permission()
        _require_free(wanted.name, self._own_companies())
        review = self._review(wanted)
        review.derive()
        if review.is_complete():
            review.add(self._calendar_problems(wanted.name, review.changes()))
        return {"bolag": wanted.name} | review.shown()

    def create(self, wanted: NewCompany, key: str) -> dict[str, Any]:
        self._require_permission()
        name, issuer = wanted.name, self.access.tokens.issuer
        tenant_id = uuid5(_COMPANIES, json.dumps([issuer, self.subject, key]))
        asked = wanted.model_dump_json(by_alias=True).encode()
        attempt = Attempt(issuer, self.subject, key, hashlib.sha256(asked).hexdigest())
        own = self._own_companies()
        if tenant_id in own:
            return self._earlier_answer(tenant_id, own[tenant_id], wanted, attempt)
        _require_free(name, own)
        changes = self._review(wanted).changes() if wanted.has_facts else []
        # Before the address is added, since the login service only takes a few.
        if changes and (problems := self._calendar_problems(name, changes)):
            raise FactsRefused(*problems)
        login = Auth0(self.settings.login_url, self.settings.client_id, self.settings.client_secret)
        login.add_address(self.access.tokens.resource(tenant_id), name)
        with tenant_session(self.access.engine, tenant_id) as conn:
            self._add_company(conn, name)
            if self._name(conn) is None:
                raise ApiError(
                    409,
                    "COMPANY_EXISTS",
                    "bolaget är redan skapat, men du har ingen roll i det längre",
                )
            answer = self._answer(tenant_id, name)
            if changes:
                answer |= self._with_facts(conn, self._add_facts(conn, changes))
                response = JSONResponse(jsonable_encoder(answer))
                attempt.save(conn, response)
                answer = json.loads(bytes(response.body))
        return answer

    def _review(self, wanted: NewCompany) -> _Review:
        review = _Review.of(wanted.start, wanted.facts or ())
        review.refuse_after(date(self.now.year + YEARS_AHEAD, 12, 31))
        return review

    def _calendar_problems(
        self, name: str, changes: Sequence[FieldChange]
    ) -> tuple[FactError, ...]:
        """Why the calendar of such a company cannot be computed. It is added and undone."""
        problems: tuple[FactError, ...] = ()
        with suppress(_Undo), tenant_session(self.access.engine, uuid4()) as conn:
            self._add_company(conn, name)
            self._add_facts(conn, changes)
            try:
                CompanyCalendar(conn, self.now).rows()
            except CalendarRefused as err:
                problems = tuple(FactError(e.code, e.message) for e in err.errors)
            except RuleError as err:
                problems = (FactError(err.code, f"{_START}: {err}"),)
            raise _Undo
        return problems

    def _add_company(self, conn: Connection, name: str) -> None:
        conn.execute(
            text("SELECT create_company(:name, :issuer, :subject)"),
            {"name": name, "issuer": self.access.tokens.issuer, "subject": self.subject},
        )

    def _add_facts(self, conn: Connection, changes: Sequence[FieldChange]) -> CompanyProfile:
        store = ProfileStore(conn)
        proposal = store.propose(changes, "Nytt bolag", self.subject)
        return store.approve(proposal.id, self.subject)

    def _earlier_answer(
        self, tenant_id: UUID, name: str, wanted: NewCompany, attempt: Attempt
    ) -> dict[str, Any]:
        """What the same call was answered. The answer is only kept when there were facts."""
        with tenant_session(self.access.engine, tenant_id) as conn:
            saved = attempt.saved_answer(conn)
        if saved is not None:
            return json.loads(bytes(saved.body))
        if name != wanted.name or wanted.has_facts:
            raise ApiError(
                422, "IDEMPOTENCY_KEY_REUSED", "anrop_id är redan använt för ett annat bolag"
            )
        return self._answer(tenant_id, name)

    def _require_permission(self) -> None:
        if self.subject not in self.settings.creators:
            raise ApiError(
                403,
                "NOT_ALLOWED",
                "du får inte skapa bolag. Den som driver servern kan tillåta det i inställningen"
                f" FAR_SKAPA_BOLAG; ditt id hos inloggningstjänsten är {self.subject}",
            )
        if self.settings.missing:
            raise ApiError(
                503,
                "NOT_CONFIGURED",
                f"servern saknar inställningen {' och '.join(self.settings.missing)}",
            )

    def _own_companies(self) -> dict[UUID, str]:
        """The names of the companies where the user has a role."""
        with self.access.engine.begin() as conn:
            conn.execute(
                text(
                    "SELECT set_config('app.issuer', :issuer, true),"
                    " set_config('app.subject', :subject, true)"
                ),
                {"issuer": self.access.tokens.issuer, "subject": self.subject},
            )
            found = [
                row["tenant_id"] for row in query_all(conn, text("SELECT tenant_id FROM members"))
            ]
        names: dict[UUID, str] = {}
        for tenant_id in found:
            with tenant_session(self.access.engine, tenant_id) as conn:
                name = self._name(conn)
            if name is not None:
                names[tenant_id] = name
        return names

    def _name(self, conn: Connection) -> str | None:
        """What the company of the transaction is called, if the user has a role in it."""
        found = query_all(
            conn,
            text(
                "SELECT t.name FROM members AS m JOIN tenants AS t USING (tenant_id)"
                " WHERE m.issuer = :issuer AND m.subject = :subject"
            ),
            issuer=self.access.tokens.issuer,
            subject=self.subject,
        )
        return found[0]["name"] if found else None

    def _answer(self, tenant_id: UUID, name: str) -> dict[str, Any]:
        address = self.access.tokens.resource(tenant_id)
        return {"bolag": name, "adress": address, "nasta_steg": list(_NEXT_STEPS)}

    def _with_facts(self, conn: Connection, profile: CompanyProfile) -> dict[str, Any]:
        """The facts, the nearest deadlines and what is left to do."""
        steps: list[str] = list(_NEXT_STEPS_WITH_FACTS)
        if profile.company_form == CompanyForm.EF:
            steps.append(HOW_TO_ENTER)
        rows = CompanyCalendar(conn, self.now).rows()
        coming = [row for row in rows if row.status == Status.COMING]
        return {
            "uppgifter": shown_facts(profile)["uppgifter"],
            "frister": [
                shown_row(row) for row in sorted(coming, key=lambda row: row.day)[:_NEAREST]
            ],
            "forsenade": sum(row.status == Status.OVERDUE for row in rows),
            "nasta_steg": steps,
        }


def _require_free(name: str, own: Mapping[UUID, str]) -> None:
    for existing in own.values():
        if " ".join(existing.split()).casefold() == name.casefold():
            raise ApiError(409, "COMPANY_EXISTS", f"du har redan en roll i bolaget {existing}")
