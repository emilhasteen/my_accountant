"""Company profiles: what the application knows about each company.

The fields are those of ``regelverk/foretagsprofil.md``. A profile only changes when a
proposal is approved, and every approval is a new version. A missing value is an error,
never a guess. The organisation number can be a personal number, so it is kept out of
messages and of every ``repr``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from itertools import pairwise
from types import MappingProxyType
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import Connection, RowMapping, text

from my_accountant.db.rows import query_all
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.rules.booking import AccountingMethod, Deferral

_ORGANISATION_NUMBER = re.compile(r"(?:\d{2})?\d{6}-?\d{4}")


class VatPeriod(StrEnum):
    """How often the company reports VAT. ``NONE`` is a company not registered for it."""

    MONTH = "MONTH"
    QUARTER = "QUARTER"
    YEAR = "YEAR"
    NONE = "NONE"


class ProfileErrorCode(StrEnum):
    INCOMPLETE_PROFILE = "INCOMPLETE_PROFILE"
    INVALID_VALUE = "INVALID_VALUE"
    UNKNOWN_FIELD = "UNKNOWN_FIELD"
    OUTDATED_PROPOSAL = "OUTDATED_PROPOSAL"
    PROPOSAL_DECIDED = "PROPOSAL_DECIDED"


class ProfileError(ValueError):
    """Why a profile or a proposal is refused. The message is in Swedish."""

    def __init__(self, code: ProfileErrorCode, message: str, field: str | None = None) -> None:
        super().__init__(f"{field}: {message}" if field else message)
        self.code = code
        self.field = field


# --- The fields ---


@dataclass(frozen=True, slots=True)
class ProfileField:
    mandatory: bool
    changes_over_time: bool
    check: Callable[[object], object]
    """The value as its type, or ``ValueError`` with what is wrong, but never the value."""
    load: Callable[[Any], object] = lambda saved: saved
    """The value from how it is saved as JSON."""


def _code(kind: type[StrEnum]) -> Callable[[object], object]:
    def check(value: object) -> object:
        if isinstance(value, str) and value in {member.value for member in kind}:
            return kind(value)
        raise ValueError(f"ska vara något av {', '.join(kind)}")

    return check


def _month(value: object) -> object:
    if type(value) is int and 1 <= value <= 12:
        return value
    raise ValueError("ska vara en månad, 1–12")


def _yes_or_no(value: object) -> object:
    if isinstance(value, bool):
        return value
    raise ValueError("ska vara ja eller nej")


def _amount(value: object) -> object:
    if isinstance(value, Money) and value.ore >= 0:
        return value
    raise ValueError("ska vara ett belopp som inte är negativt")


def _text(value: object) -> object:
    if isinstance(value, str) and value.strip():
        return value
    raise ValueError("ska vara en text som inte är tom")


def _organisation_number(value: object) -> object:
    if isinstance(value, str) and _ORGANISATION_NUMBER.fullmatch(value):
        return value
    raise ValueError("ska vara ett organisationsnummer eller personnummer, som NNNNNN-NNNN")


def _dated(
    check: Callable[[object], object], load: Callable[[Any], object] = lambda saved: saved
) -> ProfileField:
    return ProfileField(mandatory=True, changes_over_time=True, check=check, load=load)


PROFILE_FIELDS: Mapping[str, ProfileField] = MappingProxyType(
    {
        "company_form": ProfileField(True, False, _code(CompanyForm), CompanyForm),
        "organisation_number": ProfileField(False, False, _organisation_number),
        "year_end_month": _dated(_month),
        "accounting_method": _dated(_code(AccountingMethod), AccountingMethod),
        "vat_period": _dated(_code(VatPeriod), VatPeriod),
        "booking_deferral": _dated(_code(Deferral), Deferral),
        "normal_turnover": _dated(_amount, Money),
        "is_employer": _dated(_yes_or_no),
        "has_preliminary_tax": _dated(_yes_or_no),
        "eu_trade": _dated(_yes_or_no),
        "large_taxpayer": _dated(_yes_or_no),
        "industry": ProfileField(False, False, _text),
        "notes": ProfileField(False, False, _text),
    }
)
"""By the ``Kod`` of the template, in its order."""

_NEVER_CHANGE = {"company_form", "organisation_number"}


# --- Profiles ---


@dataclass(frozen=True, slots=True)
class Dated[T]:
    """A value that applies from a day until the next one does."""

    valid_from: date
    value: T


@dataclass(frozen=True, slots=True)
class ProfileValues:
    """The profile on one day."""

    company_form: CompanyForm
    organisation_number: str | None = field(repr=False)
    """``None`` until it is entered. Whoever needs it says so, and never guesses."""
    year_end_month: int
    accounting_method: AccountingMethod
    vat_period: VatPeriod
    booking_deferral: Deferral
    normal_turnover: Money
    is_employer: bool
    has_preliminary_tax: bool
    eu_trade: bool
    large_taxpayer: bool
    industry: str | None
    notes: str | None


@dataclass(frozen=True, slots=True)
class YearDifference:
    """A financial year in Fortnox that does not end in the month of the profile."""

    financial_year: FinancialYear
    year_end_month: int


@dataclass(frozen=True, slots=True)
class CompanyProfile:
    """One version. What changes over time is every value with its first day, oldest first."""

    version: int
    approved_by: str
    approved_at: datetime
    company_form: CompanyForm
    organisation_number: str | None = field(repr=False)
    """``None`` until it is entered. Whoever needs it says so, and never guesses."""
    year_end_month: tuple[Dated[int], ...]
    accounting_method: tuple[Dated[AccountingMethod], ...]
    vat_period: tuple[Dated[VatPeriod], ...]
    booking_deferral: tuple[Dated[Deferral], ...]
    normal_turnover: tuple[Dated[Money], ...]
    is_employer: tuple[Dated[bool], ...]
    has_preliminary_tax: tuple[Dated[bool], ...]
    eu_trade: tuple[Dated[bool], ...]
    large_taxpayer: tuple[Dated[bool], ...]
    industry: str | None
    notes: str | None

    def on(self, day: date) -> ProfileValues:
        """The values on a day. One that has none that day is ``INCOMPLETE_PROFILE``."""
        values: dict[str, Any] = {}
        for name, kind in PROFILE_FIELDS.items():
            value: Any = getattr(self, name)
            if kind.changes_over_time:
                value = _value_on(value, day)
                if value is None:
                    raise ProfileError(
                        ProfileErrorCode.INCOMPLETE_PROFILE, f"saknar värde {day}", name
                    )
            values[name] = value
        return ProfileValues(**values)

    def differences(self, financial_years: Iterable[FinancialYear]) -> tuple[YearDifference, ...]:
        """The years in Fortnox that end in another month. Fortnox is the one that applies.

        A year when the bookkeeping ceased ends on any day, and nothing is said about
        years before the profile's first value.
        """
        found: list[YearDifference] = []
        for year in financial_years:
            month = _value_on(self.year_end_month, year.end)
            if month not in (None, year.end.month) and year.deviation != YearDeviation.CEASED:
                found.append(YearDifference(year, month))
        return tuple(found)


def _value_on[T](timeline: Sequence[Dated[T]], day: date) -> T | None:
    return next((d.value for d in reversed(timeline) if d.valid_from <= day), None)


# --- Proposals ---


@dataclass(frozen=True, slots=True, repr=False)
class FieldChange:
    """A wish to change a field, by its ``Kod`` in the template."""

    field: str
    value: object
    valid_from: date | None = None
    """The first day of the value, for the fields that change over time."""

    def __repr__(self) -> str:
        value = _shown(self.field, self.value)
        return f"FieldChange({self.field!r}, {value}, {self.valid_from!r})"


@dataclass(frozen=True, slots=True, repr=False)
class ProposedChange:
    field: str
    old: object
    """What applies today or, for a field that changes over time, on ``valid_from``."""
    new: object
    valid_from: date | None

    def __repr__(self) -> str:
        old, new = _shown(self.field, self.old), _shown(self.field, self.new)
        return f"ProposedChange({self.field!r}, {old} -> {new}, {self.valid_from!r})"


@dataclass(frozen=True, slots=True)
class ProfileProposal:
    id: UUID
    based_on: int
    """The version that it changes, or 0 if there is none."""
    changes: tuple[ProposedChange, ...]
    reason: str
    proposed_by: str
    proposed_at: datetime


def _shown(name: str, value: object) -> str:
    return "'***'" if name == "organisation_number" and value is not None else repr(value)


class ProfileStore:
    """The profile of the tenant of the given transaction."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def current(self) -> CompanyProfile | None:
        found = query_all(
            self._conn, text("SELECT * FROM company_profiles ORDER BY version DESC LIMIT 1")
        )
        return _profile(found[0]) if found else None

    def history(self) -> tuple[CompanyProfile, ...]:
        """Every version, oldest first."""
        rows = query_all(self._conn, text("SELECT * FROM company_profiles ORDER BY version"))
        return tuple(_profile(row) for row in rows)

    def propose(
        self, changes: Sequence[FieldChange], reason: str, proposed_by: str
    ) -> ProfileProposal:
        """Save a proposal, or raise ``ProfileError``. Nothing applies until it is approved."""
        _require(reason, "det saknas en anledning till ändringen")
        _require(proposed_by, "det saknas vem som föreslog ändringen")
        if not changes:
            raise ValueError("förslaget ändrar ingenting")
        profile = self.current()
        before = _state_of(profile)
        checked = [_checked(change) for change in changes]
        _validate(before, _changed(before, checked))
        proposal = ProfileProposal(
            uuid4(),
            profile.version if profile else 0,
            tuple(
                ProposedChange(c.field, _old_value(before, c), c.value, c.valid_from)
                for c in checked
            ),
            reason,
            proposed_by,
            datetime.now(UTC),
        )
        self._conn.execute(
            text(
                "INSERT INTO profile_proposals"
                " (id, based_on, changes, reason, proposed_by, proposed_at) VALUES"
                " (:id, :based_on, CAST(:changes AS jsonb), :reason, :proposed_by, :proposed_at)"
            ),
            {f.name: getattr(proposal, f.name) for f in fields(proposal)}
            | {"changes": _to_json([_saved_change(change) for change in proposal.changes])},
        )
        return proposal

    def approve(self, proposal_id: UUID, approved_by: str) -> CompanyProfile:
        """Make the proposal a new version, unless the profile has changed since."""
        _require(approved_by, "det saknas vem som godkände förslaget")
        row = self._undecided(proposal_id)
        profile = self.current()
        version = profile.version if profile else 0
        if row["based_on"] != version:
            raise ProfileError(
                ProfileErrorCode.OUTDATED_PROPOSAL,
                f"förslaget bygger på version {row['based_on']}, men version {version} gäller nu",
            )
        before = _state_of(profile)
        after = _changed(before, [_loaded_change(saved) for saved in row["changes"]])
        _validate(before, after)
        now = datetime.now(UTC)
        self._decide(proposal_id, True, approved_by, now)
        self._conn.execute(
            text(
                "INSERT INTO company_profiles"
                " (version, proposal_id, fields, approved_by, approved_at)"
                " VALUES (:version, :proposal, CAST(:fields AS jsonb), :by, :now)"
            ),
            {
                "version": version + 1,
                "proposal": proposal_id,
                "fields": _to_json(after),
                "by": approved_by,
                "now": now,
            },
        )
        return CompanyProfile(version + 1, approved_by, now, **_all_fields(after))

    def reject(self, proposal_id: UUID, rejected_by: str) -> None:
        _require(rejected_by, "det saknas vem som avvisade förslaget")
        self._undecided(proposal_id)
        self._decide(proposal_id, False, rejected_by, datetime.now(UTC))

    def _undecided(self, proposal_id: UUID) -> RowMapping:
        """The proposal. The lock makes the tenant's decisions one at a time."""
        self._conn.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "hashtextextended('profile ' || current_setting('app.tenant_id'), 0))"
            )
        )
        found = query_all(
            self._conn, text("SELECT * FROM profile_proposals WHERE id = :id"), id=proposal_id
        )
        if not found:
            raise LookupError(f"förslaget {proposal_id} finns inte")
        if found[0]["approved"] is not None:
            decision = "godkänt" if found[0]["approved"] else "avvisat"
            raise ProfileError(ProfileErrorCode.PROPOSAL_DECIDED, f"förslaget är redan {decision}")
        return found[0]

    def _decide(self, proposal_id: UUID, approved: bool, by: str, now: datetime) -> None:
        self._conn.execute(
            text(
                "UPDATE profile_proposals"
                " SET approved = :approved, decided_by = :by, decided_at = :now WHERE id = :id"
            ),
            {"approved": approved, "by": by, "now": now, "id": proposal_id},
        )


def _require(value: str, problem: str) -> None:
    if not value.strip():
        raise ValueError(problem)


# --- The state: every field that has a value, by name. One that changes over time is a
# tuple of ``Dated``, oldest first. ---

type _State = dict[str, Any]


def _state_of(profile: CompanyProfile | None) -> _State:
    if profile is None:
        return {}
    values = {name: getattr(profile, name) for name in PROFILE_FIELDS}
    return {name: value for name, value in values.items() if value is not None}


def _all_fields(state: _State) -> _State:
    return {name: state.get(name) for name in PROFILE_FIELDS}


def _invalid(name: str, problem: str) -> ProfileError:
    return ProfileError(ProfileErrorCode.INVALID_VALUE, problem, name)


def _checked(change: FieldChange) -> FieldChange:
    """The change with its value as the right type."""
    kind = PROFILE_FIELDS.get(change.field)
    if kind is None:
        raise ProfileError(ProfileErrorCode.UNKNOWN_FIELD, "finns inte i mallen", change.field)
    if kind.changes_over_time and change.valid_from is None:
        raise _invalid(change.field, "behöver ett startdatum")
    if not kind.changes_over_time and change.valid_from is not None:
        raise _invalid(change.field, "har inget startdatum")
    if change.value is None and not kind.mandatory:
        return change
    try:
        return FieldChange(change.field, kind.check(change.value), change.valid_from)
    except ValueError as err:
        raise _invalid(change.field, str(err)) from None


def _changed(state: _State, changes: Iterable[FieldChange]) -> _State:
    """The state after the changes. Values from later days are kept."""
    after = dict(state)
    seen: set[tuple[str, date | None]] = set()
    for change in changes:
        if (change.field, change.valid_from) in seen:
            raise _invalid(change.field, "får två värden från samma dag")
        seen.add((change.field, change.valid_from))
        if change.valid_from is not None:
            timeline = {d.valid_from: d for d in after.get(change.field, ())}
            timeline[change.valid_from] = Dated(change.valid_from, change.value)
            after[change.field] = tuple(timeline[day] for day in sorted(timeline))
        elif change.value is None:
            after.pop(change.field, None)
        else:
            after[change.field] = change.value
    return after


def _old_value(state: _State, change: FieldChange) -> object:
    if change.valid_from is None:
        return state.get(change.field)
    return _value_on(state.get(change.field, ()), change.valid_from)


def _validate(before: _State, after: _State) -> None:
    """The rules that involve more than one value."""
    for name, kind in PROFILE_FIELDS.items():
        if kind.mandatory and name not in after:
            raise ProfileError(ProfileErrorCode.INCOMPLETE_PROFILE, "uppgiften saknas", name)
    for name in _NEVER_CHANGE:
        if name in before and before[name] != after.get(name):
            raise _invalid(name, "kan inte ändras")
    year_ends: tuple[Dated[int], ...] = after["year_end_month"]
    if after["company_form"] == CompanyForm.EF and any(d.value != 12 for d in year_ends):
        raise _invalid(
            "year_end_month", "en enskild firma har kalenderår som räkenskapsår (BFL 3 kap. 1 §)"
        )
    # The first value may start on any day, since a business can. The same method again is
    # no change, so a profile can be filled in backwards.
    methods: tuple[Dated[AccountingMethod], ...] = after["accounting_method"]
    for earlier, later in pairwise(methods):
        day = later.valid_from
        year_end = _value_on(year_ends, day - timedelta(days=1)) or year_ends[0].value
        starts_a_year = (day.month, day.day) == (year_end % 12 + 1, 1)
        if later.value != earlier.value and not starts_a_year:
            raise _invalid(
                "accounting_method",
                f"kan bara ändras från ett räkenskapsårs första dag, inte {day}",
            )


# --- JSON ---


def _to_json(value: object) -> str:
    return json.dumps(value, default=_json_value, ensure_ascii=False)


def _json_value(value: object) -> object:
    if isinstance(value, Money):
        return value.ore
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Dated):
        dated = cast(Dated[object], value)
        return {"valid_from": dated.valid_from, "value": dated.value}
    raise TypeError(f"{type(value).__name__} kan inte sparas")


def _saved_change(change: ProposedChange) -> dict[str, object]:
    return {f.name: getattr(change, f.name) for f in fields(change)}


def _loaded_change(saved: Mapping[str, Any]) -> FieldChange:
    name, value, day = saved["field"], saved["new"], saved["valid_from"]
    return FieldChange(
        name,
        None if value is None else PROFILE_FIELDS[name].load(value),
        None if day is None else date.fromisoformat(day),
    )


def _profile(row: RowMapping) -> CompanyProfile:
    state: _State = {}
    for name, saved in row["fields"].items():
        kind = PROFILE_FIELDS[name]
        state[name] = (
            tuple(Dated(date.fromisoformat(d["valid_from"]), kind.load(d["value"])) for d in saved)
            if kind.changes_over_time
            else kind.load(saved)
        )
    return CompanyProfile(
        row["version"], row["approved_by"], row["approved_at"], **_all_fields(state)
    )
