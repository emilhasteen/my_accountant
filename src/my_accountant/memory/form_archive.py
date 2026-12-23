"""The form archive: every definition of forms, fields and tax parameters.

Shared by all companies. Nothing is changed or removed: a definition is a new
version, and a withdrawal is a row of its own. What applies follows from them.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, TextIO, cast
from uuid import UUID, uuid4

from sqlalchemy import Connection, text

from my_accountant import forms
from my_accountant.db.rows import query_all
from my_accountant.forms import (
    Archive,
    FieldDefinition,
    FieldKey,
    FormDefinition,
    FormError,
    FormErrorCode,
    TaxParameter,
    TaxPeriod,
    check,
)
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money

Definition = FieldDefinition | FormDefinition | TaxParameter


class _Kind(StrEnum):
    FIELD = "FIELD"
    FORM = "FORM"
    PARAMETER = "PARAMETER"


class ArchiveError(Exception):
    """Why the archive refuses. ``code`` is stable; the message is in Swedish."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FormProposal:
    """A definition that waits for approval. It is never used to fill in a form."""

    id: UUID
    definition: Definition
    reasoning: str
    errors: tuple[FormError, ...]
    """What the check found when the definition was proposed."""


@dataclass(frozen=True, slots=True)
class Withdrawal:
    reason: str
    approved_by: str
    at: datetime


@dataclass(frozen=True)
class Version:
    number: int
    definition: Definition
    reasoning: str
    approved_by: str
    approved_at: datetime
    withdrawal: Withdrawal | None


class FormArchive:
    """Works in the caller's transaction."""

    def __init__(self, conn: Connection, moment: datetime | None = None) -> None:
        self._conn = conn
        self._moment = moment

    def propose(self, definition: Definition, reasoning: str) -> FormProposal:
        """Save a proposal, also one that the check refuses, with what is wrong."""
        self._writable()
        _require(reasoning, "resonemanget saknas")
        if isinstance(definition, FormDefinition):
            # What is proposed, shown and saved has the code that the kernel compares with.
            definition = replace(definition, code=_code(definition.code))
        kind, name = _identity(definition)
        # Read before the check, so that a change in between makes the proposal stale.
        versions, withdrawals = self._seen(kind, name)
        proposal = FormProposal(uuid4(), definition, reasoning, tuple(self._check(definition)))
        self._conn.execute(
            text(
                "INSERT INTO kompetens.proposals VALUES (:id, :kind, :name,"
                " CAST(:definition AS jsonb), :reasoning, CAST(:errors AS jsonb),"
                " :versions, :withdrawals, :at)"
            ),
            {
                "id": proposal.id,
                "kind": kind,
                "name": name,
                "definition": _dump(definition),
                "reasoning": reasoning,
                "errors": _dump(proposal.errors),
                "versions": versions,
                "withdrawals": withdrawals,
                "at": datetime.now(UTC),
            },
        )
        return proposal

    def save(self, proposal_id: UUID, approved_by: str) -> Version:
        """Make exactly the proposed definition a new version."""
        _require(approved_by, "det saknas vem som godkände")
        self._lock()
        found = query_all(
            self._conn,
            text("SELECT * FROM kompetens.proposals WHERE id = :id"),
            id=proposal_id,
        )
        if not found:
            raise LookupError(f"förslaget {proposal_id} finns inte")
        proposal = found[0]
        kind, name = _Kind(proposal["kind"]), proposal["name"]
        seen = self._seen(kind, name)
        if seen != (proposal["seen_versions"], proposal["seen_withdrawals"]):
            raise ArchiveError("STALE", f"{name} har ändrats sedan förslaget")
        definition = cast(Definition, _load(proposal["definition"]))
        if errors := self._check(definition):
            raise ArchiveError(errors[0].code, "; ".join(e.message for e in errors))
        version = Version(
            seen[0] + 1,
            definition,
            proposal["reasoning"],
            approved_by,
            datetime.now(UTC),
            None,
        )
        self._add_version(kind, name, version)
        return version

    def withdraw(self, key: FieldKey | str, version: int, reason: str, approved_by: str) -> None:
        """The version stops applying but is kept. What it replaced stays replaced."""
        _require(reason, "skälet saknas")
        _require(approved_by, "det saknas vem som godkände")
        self._lock()
        kind, name = self._named(key)
        found = [v for v in self.history(key) if v.number == version]
        if not found or found[0].withdrawal:
            raise LookupError(f"{name} har ingen version {version} som gäller")
        self._add_withdrawal(
            kind, name, version, Withdrawal(reason, approved_by, datetime.now(UTC))
        )

    def definition(self, key: FieldKey, period: TaxPeriod) -> Version | None:
        self._verified(key.form, period)
        for version in self._live(_Kind.FIELD, str(key)):
            found = cast(FieldDefinition, version.definition)
            if _applies(found, period):
                return version
        return None

    def form(self, code: str, period: TaxPeriod) -> Version | None:
        return self._verified(_code(code), period)

    def history(self, what: FieldKey | str) -> list[Version]:
        kind, name = self._named(what)
        return self._versions().get((kind, name), [])

    def gaps(self, code: str) -> tuple[FieldKey, ...]:
        return self.snapshot().gaps(_code(code))

    def snapshot(self) -> Archive:
        """Everything that applies, as the kernel's ``Archive``."""
        found: dict[_Kind, list[Definition]] = {kind: [] for kind in _Kind}
        for (kind, _), versions in self._versions().items():
            found[kind] += [v.definition for v in _applying(versions)]
        return Archive(
            tuple(cast(list[FormDefinition], found[_Kind.FORM])),
            tuple(cast(list[FieldDefinition], found[_Kind.FIELD])),
            tuple(cast(list[TaxParameter], found[_Kind.PARAMETER])),
        )

    def at(self, moment: datetime) -> FormArchive:
        """The archive as it was at ``moment``. It can only be read."""
        return FormArchive(self._conn, moment)

    def export(self) -> str:
        """The whole archive with its history, as JSON."""
        if self._moment:
            raise RuntimeError("an export is of the whole archive, not of a moment")
        tables = {
            name: [
                dict(row)
                for row in query_all(
                    self._conn,
                    text(f"SELECT {', '.join(columns)} FROM kompetens.{name} ORDER BY {order}"),
                )
            ]
            for name, (columns, order) in _TABLES.items()
        }
        return json.dumps(tables, default=_text_of, ensure_ascii=False)

    def load(self, file: TextIO) -> None:
        """Read an export into an empty archive."""
        self._lock()
        for name in _TABLES:
            if query_all(self._conn, text(f"SELECT 1 FROM kompetens.{name} LIMIT 1")):
                raise ArchiveError(
                    "NOT_EMPTY", "arkivet är inte tomt, en export läses bara in i ett tomt arkiv"
                )
        tables: dict[str, list[dict[str, Any]]] = json.load(file)
        for name, (columns, _) in _TABLES.items():
            if not tables[name]:
                continue
            # The names come from here, never from the file.
            values = ", ".join(
                f"CAST(:{c} AS jsonb)" if c in _JSON_COLUMNS else f":{c}" for c in columns
            )
            self._conn.execute(
                text(f"INSERT INTO kompetens.{name} ({', '.join(columns)}) VALUES ({values})"),
                [
                    {c: json.dumps(row[c]) if c in _JSON_COLUMNS else row[c] for c in columns}
                    for row in tables[name]
                ],
            )

    def _writable(self) -> None:
        if self._moment:
            raise RuntimeError("the archive as it was can only be read")

    def _lock(self) -> None:
        """One change at a time: a check reads more than the name that is changed."""
        self._writable()
        self._conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('kompetens', 0))"))

    def _named(self, what: FieldKey | str) -> tuple[_Kind, str]:
        if isinstance(what, FieldKey):
            return _Kind.FIELD, str(what)
        code = _code(what)
        is_form = (_Kind.FORM, code) in self._versions()
        return (_Kind.FORM, code) if is_form else (_Kind.PARAMETER, what)

    def _versions(self) -> dict[tuple[_Kind, str], list[Version]]:
        """Every version as known at the moment, oldest first."""
        limit = self._moment or datetime.max.replace(tzinfo=UTC)
        withdrawn = {
            (row["kind"], row["name"], row["number"]): Withdrawal(
                row["reason"], row["approved_by"], row["at"].astimezone(UTC)
            )
            for row in query_all(
                self._conn,
                text("SELECT * FROM kompetens.withdrawals WHERE at <= :limit"),
                limit=limit,
            )
        }
        found: dict[tuple[_Kind, str], list[Version]] = {}
        for row in query_all(
            self._conn,
            text(
                "SELECT * FROM kompetens.versions WHERE approved_at <= :limit"
                " ORDER BY kind, name, number"
            ),
            limit=limit,
        ):
            found.setdefault((_Kind(row["kind"]), row["name"]), []).append(
                Version(
                    row["number"],
                    cast(Definition, _load(row["definition"])),
                    row["reasoning"],
                    row["approved_by"],
                    row["approved_at"].astimezone(UTC),
                    withdrawn.get((row["kind"], row["name"], row["number"])),
                )
            )
        return found

    def _live(self, kind: _Kind, name: str) -> list[Version]:
        return _applying(self._versions().get((kind, name), []))

    def _verified(self, code: str, period: TaxPeriod) -> Version:
        """The form, if somebody has checked it for the period."""
        for version in self._live(_Kind.FORM, code):
            found = cast(FormDefinition, version.definition)
            if any(v.period == period for v in found.verified_periods):
                return version
        raise ArchiveError("NOT_VERIFIED", f"{code} är inte kontrollerad för {period}")

    def _seen(self, kind: _Kind, name: str) -> tuple[int, int]:
        versions = self._versions().get((kind, name), [])
        return len(versions), sum(1 for v in versions if v.withdrawal)

    def _check(self, definition: Definition) -> list[FormError]:
        """The kernel's check against what applies, without what would be replaced."""
        match definition:
            case FormDefinition():
                return [
                    _missing_source(f"{definition.code} {verified.period}")
                    for verified in definition.verified_periods
                    if not verified.source.strip()
                ]
            case TaxParameter():
                return [] if definition.source.strip() else [_missing_source(definition.name)]
            case FieldDefinition():
                pass
        archive = self.snapshot()
        kept = tuple(
            other
            for other in archive.fields
            if other.key != definition.key or _start(other) != _start(definition)
        )
        return check(definition, replace(archive, fields=kept))

    def _add_version(self, kind: _Kind, name: str, version: Version) -> None:
        self._conn.execute(
            text(
                "INSERT INTO kompetens.versions VALUES (:kind, :name, :number,"
                " CAST(:definition AS jsonb), :reasoning, :by, :at)"
            ),
            {
                "kind": kind,
                "name": name,
                "number": version.number,
                "definition": _dump(version.definition),
                "reasoning": version.reasoning,
                "by": version.approved_by,
                "at": version.approved_at,
            },
        )

    def _add_withdrawal(self, kind: _Kind, name: str, number: int, withdrawal: Withdrawal) -> None:
        self._conn.execute(
            text(
                "INSERT INTO kompetens.withdrawals VALUES"
                " (:kind, :name, :number, :reason, :by, :at)"
            ),
            {
                "kind": kind,
                "name": name,
                "number": number,
                "reason": withdrawal.reason,
                "by": withdrawal.approved_by,
                "at": withdrawal.at,
            },
        )


# The columns and order of each table, in the order in which they can be read in again.
_TABLES = {
    "proposals": (
        (
            "id",
            "kind",
            "name",
            "definition",
            "reasoning",
            "errors",
            "seen_versions",
            "seen_withdrawals",
            "proposed_at",
        ),
        "proposed_at, id",
    ),
    "versions": (
        ("kind", "name", "number", "definition", "reasoning", "approved_by", "approved_at"),
        "kind, name, number",
    ),
    "withdrawals": (
        ("kind", "name", "number", "reason", "approved_by", "at"),
        "kind, name, number",
    ),
}
_JSON_COLUMNS = ("definition", "errors")


def _text_of(value: object) -> str:
    match value:
        case datetime():
            return value.isoformat()
        case UUID():
            return str(value)
        case _:
            raise TypeError(f"kan inte exporteras: {value!r}")


def _identity(definition: Definition) -> tuple[_Kind, str]:
    match definition:
        case FieldDefinition():
            return _Kind.FIELD, str(definition.key)
        case FormDefinition():
            return _Kind.FORM, _code(definition.code)
        case TaxParameter():
            return _Kind.PARAMETER, definition.name


def _code(code: str) -> str:
    """A form's code as it is written in the keys of its fields."""
    return FieldKey(code, "-").form


def _missing_source(what: str) -> FormError:
    return FormError(FormErrorCode.MISSING_SOURCE, f"{what}: källa saknas")


def _start(definition: FieldDefinition | TaxParameter) -> TaxPeriod:
    """A year stands for all its periods, so it starts in the first."""
    first = definition.valid_from
    return first if isinstance(first, TaxPeriod) else TaxPeriod(first, 1)


def _applies(definition: FieldDefinition, period: TaxPeriod) -> bool:
    last = definition.valid_to
    if isinstance(last, int):
        last = TaxPeriod(last, 4)
    return _start(definition) <= period and (last is None or period <= last)


def _applying(versions: Iterable[Version]) -> list[Version]:
    """The versions that are neither replaced by a later one nor withdrawn.

    A later version replaces those with the same start, and a form as a whole.
    It still has replaced them after it has been withdrawn itself.
    """
    latest: dict[TaxPeriod | None, Version] = {}
    for version in versions:
        found = version.definition
        latest[None if isinstance(found, FormDefinition) else _start(found)] = version
    return sorted((v for v in latest.values() if not v.withdrawal), key=lambda v: v.number)


# --- Definitions as JSON ---

_CLASSES: dict[str, type] = {
    cls.__name__: cls
    for cls in (*(getattr(forms, name) for name in forms.__all__), AccountNumber, Money)
    if isinstance(cls, type) and is_dataclass(cls)
}
_ENUMS: dict[str, type[StrEnum]] = {
    cls.__name__: cls
    for cls in (
        forms.Unit,
        forms.Box,
        forms.Measure,
        forms.Comparison,
        forms.FormErrorCode,
        CompanyForm,
    )
}
_VARIADIC = ("Sum", "Product", "Min", "Max")


def _encode(value: object) -> object:
    """A value as JSON that can be read back as the same type."""
    match value:
        case StrEnum():
            return {"$": "enum", "type": type(value).__name__, "value": value.value}
        case None | str() | int():
            return value
        case Decimal():
            return {"$": "decimal", "value": str(value)}
        case tuple():
            return [_encode(item) for item in cast(tuple[object, ...], value)]
        case frozenset():
            items = [_encode(item) for item in cast(frozenset[object], value)]
            return {"$": "set", "value": sorted(items, key=json.dumps)}
        case Mapping():
            pairs = cast(Mapping[object, object], value).items()
            return {"$": "map", "value": [[_encode(k), _encode(v)] for k, v in pairs]}
        case _ if is_dataclass(value):
            return {
                "$": type(value).__name__,
                **{f.name: _encode(getattr(value, f.name)) for f in fields(value)},
            }
        case _:
            raise TypeError(f"kan inte sparas: {value!r}")


def _load(value: Any) -> Any:
    if isinstance(value, list):
        return tuple(_load(item) for item in cast(list[Any], value))
    if not isinstance(value, dict):
        return value
    found = dict(cast(dict[str, Any], value))
    tag = found.pop("$")
    match tag:
        case "enum":
            return _ENUMS[found["type"]](found["value"])
        case "decimal":
            return Decimal(found["value"])
        case "set":
            return frozenset(_load(item) for item in found["value"])
        case "map":
            return {_load(k): _load(v) for k, v in found["value"]}
        case _:
            parts = {name: _load(part) for name, part in found.items()}
            if tag in _VARIADIC:
                return _CLASSES[tag](*parts["operands"])
            return _CLASSES[tag](**parts)


def _dump(value: object) -> str:
    return json.dumps(_encode(value), ensure_ascii=False)


def _require(value: str, message: str) -> None:
    if not value.strip():
        raise ValueError(message)
