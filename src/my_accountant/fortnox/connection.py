"""Which company at Fortnox a company here is connected to.

The user approves in the browser and then confirms in Claude. Until then the approval waits,
and nothing is read with it. The organisation number of a sole trader is a personal number:
it is compared here, and never shown.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from typing import Any
from uuid import UUID

from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from my_accountant.db.rows import query_all
from my_accountant.db.session import tenant_session
from my_accountant.fortnox import FortnoxError, not_connected, unavailable
from my_accountant.fortnox.auth import FortnoxSettings, Login
from my_accountant.fortnox.client import FortnoxClient, Transport, reading
from my_accountant.fortnox.ratelimit import RateLimiter
from my_accountant.memory.profile import ProfileStore

__all__ = ["Fortnox", "FortnoxSettings", "Links", "fortnox"]

_LINK_WORKS = timedelta(minutes=15)
_STATE = re.compile(r"([0-9a-f]{32})\.[A-Za-z0-9_-]{43}")


class NumberMatch(StrEnum):
    """Whether the company at Fortnox has the organisation number of the profile."""

    SAME = "stämmer"
    DIFFERENT = "stämmer inte"
    UNKNOWN = "saknas i bolagets uppgifter"


@dataclass(frozen=True, slots=True)
class Connected:
    name: str
    confirmed_at: datetime
    confirmed_by: str


@dataclass(frozen=True, slots=True)
class Waiting:
    """Approved at Fortnox but not yet confirmed."""

    name: str
    number: NumberMatch


@dataclass(frozen=True, slots=True)
class Status:
    connected: Connected | None
    waiting: Waiting | None


@dataclass(frozen=True, slots=True)
class _Company:
    """A company as Fortnox describes it."""

    tenant_id: int
    name: str
    number: str = field(repr=False)


class Fortnox:
    """The way to Fortnox. There is one per application, so that the limit is shared."""

    def __init__(
        self,
        settings: FortnoxSettings,
        *,
        transport: Transport | None = None,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._clock = clock
        self._sleep = sleep
        self._login = Login(settings, transport, clock)
        self._http = reading(transport)
        self._limiters: dict[int, RateLimiter] = {}

    def client(self, tenant_id: int) -> FortnoxClient:
        """The client for a company, by its ``TenantId`` at Fortnox."""
        return FortnoxClient(
            self._http,
            # In one step, so that two requests at once cannot get one each.
            self._limiters.setdefault(tenant_id, self._limiter()),
            self._sleep,
            lambda: self._login.token(tenant_id),
            lambda token: self._login.forget(tenant_id, token),
        )

    def connected_client(self, conn: Connection) -> FortnoxClient:
        """The client for the company of the transaction, or ``NOT_CONNECTED``."""
        query = text("SELECT fortnox_tenant_id FROM fortnox_connections WHERE confirmed")
        found = query_all(conn, query)
        if not found:
            raise not_connected()
        return self.client(found[0]["fortnox_tenant_id"])

    def now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), UTC)

    def link(self, state: str, redirect_uri: str) -> str:
        return self._login.link(state, redirect_uri)

    def approved(self, code: str, redirect_uri: str) -> _Company:
        """The company that the user chose at Fortnox."""
        token = self._login.exchange(code, redirect_uri)
        # Which company it is, and so which limit it has, is not known until it has answered.
        client = FortnoxClient(
            self._http, self._limiter(), self._sleep, lambda: token, lambda _: None
        )
        try:
            found: dict[str, Any] = client.get("companyinformation").json()["CompanyInformation"]
            return _Company(
                int(found["DatabaseNumber"]),
                str(found["CompanyName"]),
                str(found.get("OrganizationNumber") or ""),
            )
        except (ValueError, TypeError, KeyError):
            raise unavailable() from None

    def forget(self, tenant_id: int) -> None:
        self._login.forget(tenant_id)

    def _limiter(self) -> RateLimiter:
        return RateLimiter(self._clock, self._sleep)


@lru_cache(maxsize=1)
def fortnox() -> Fortnox:
    """The way to Fortnox as configured by the environment."""
    return Fortnox(FortnoxSettings.from_env(os.environ))


# --- The link ---


class LinkNotValid(Exception):
    """The browser came back with a link that is used, too old or made up."""


class Links:
    """Links to Fortnox. Each belongs to one company and works once."""

    def __init__(self, fortnox: Fortnox, redirect_uri: str) -> None:
        self._fortnox = fortnox
        self._redirect_uri = redirect_uri

    def create(self, conn: Connection, tenant_id: UUID, subject: str) -> str:
        """A link for the company of the transaction."""
        state = f"{tenant_id.hex}.{secrets.token_urlsafe(32)}"
        link = self._fortnox.link(state, self._redirect_uri)
        now = self._fortnox.now()
        conn.execute(
            text("DELETE FROM fortnox_links WHERE created_at <= :limit"),
            {"limit": now - _LINK_WORKS},
        )
        conn.execute(
            text(
                "INSERT INTO fortnox_links (state_hash, created_at, created_by)"
                " VALUES (:hash, :now, :subject)"
            ),
            {"hash": _hash(state), "now": now, "subject": subject},
        )
        return link

    def use(self, engine: Engine, state: str) -> UUID:
        """The company that the link was made for. It does not work again after this."""
        parts = _STATE.fullmatch(state)
        if parts is None:
            raise LinkNotValid
        # The company is only a claim until the random part has been found in it.
        tenant_id = UUID(parts[1])
        with tenant_session(engine, tenant_id) as conn:
            used = query_all(
                conn,
                text(
                    "DELETE FROM fortnox_links WHERE state_hash = :hash AND created_at > :limit"
                    " RETURNING state_hash"
                ),
                hash=_hash(state),
                limit=self._fortnox.now() - _LINK_WORKS,
            )
        if not used:
            raise LinkNotValid
        return tenant_id

    def approve(self, engine: Engine, tenant_id: UUID, code: str) -> str:
        """Save the company that was approved, to be confirmed. Its name at Fortnox."""
        company = self._fortnox.approved(code, self._redirect_uri)
        with tenant_session(engine, tenant_id) as conn:
            conn.execute(
                text(
                    "INSERT INTO fortnox_connections"
                    " (confirmed, fortnox_tenant_id, name, organisation_number)"
                    " VALUES (false, :tenant_id, :name, :number)"
                    " ON CONFLICT (tenant_id, confirmed) DO UPDATE SET"
                    " fortnox_tenant_id = excluded.fortnox_tenant_id, name = excluded.name,"
                    " organisation_number = excluded.organisation_number"
                ),
                {"tenant_id": company.tenant_id, "name": company.name, "number": company.number},
            )
        return company.name


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


# --- The connection ---


class ConnectionStore:
    """The connection of the company of the given transaction."""

    def __init__(self, conn: Connection, fortnox: Fortnox) -> None:
        self._conn = conn
        self._fortnox = fortnox

    def status(self) -> Status:
        rows = {
            row["confirmed"]: row
            for row in query_all(self._conn, text("SELECT * FROM fortnox_connections"))
        }
        connected, waiting = rows.get(True), rows.get(False)
        return Status(
            Connected(connected["name"], connected["confirmed_at"], connected["confirmed_by"])
            if connected
            else None,
            Waiting(waiting["name"], self._compare(waiting["organisation_number"]))
            if waiting
            else None,
        )

    def confirm(self, subject: str) -> None:
        """Use the approval that waits, in place of any earlier one."""
        # A new approval must not take the place of the one that is checked here.
        self._conn.execute(text("SELECT FROM fortnox_connections WHERE NOT confirmed FOR UPDATE"))
        waiting = self.status().waiting
        if waiting is None:
            raise _nothing_to_confirm()
        if waiting.number is NumberMatch.DIFFERENT:
            raise FortnoxError(
                409,
                "WRONG_COMPANY",
                f"{waiting.name} har ett annat organisationsnummer än det här bolaget. Koppla igen"
                " med koppla_fortnox och välj rätt bolag i Fortnox",
            )
        self._delete(confirmed=True)
        try:
            self._conn.execute(
                text(
                    "UPDATE fortnox_connections"
                    " SET confirmed = true, confirmed_at = :now, confirmed_by = :subject"
                    " WHERE NOT confirmed"
                ),
                {"now": self._fortnox.now(), "subject": subject},
            )
        except IntegrityError:
            raise FortnoxError(
                409,
                "ALREADY_CONNECTED",
                "det bolaget i Fortnox är redan kopplat till ett annat bolag i appen",
            ) from None

    def decline(self) -> None:
        """Forget the approval that waits."""
        if not self._delete(confirmed=False):
            raise _nothing_to_confirm()

    def remove(self) -> None:
        """Forget the connection, any approval that waits, and every link."""
        self._delete(confirmed=False)
        self._delete(confirmed=True)
        self._conn.execute(text("DELETE FROM fortnox_links"))

    def _delete(self, *, confirmed: bool) -> bool:
        deleted = query_all(
            self._conn,
            text(
                "DELETE FROM fortnox_connections WHERE confirmed = :confirmed"
                " RETURNING fortnox_tenant_id"
            ),
            confirmed=confirmed,
        )
        for row in deleted:
            self._fortnox.forget(row["fortnox_tenant_id"])
        return bool(deleted)

    def _compare(self, theirs: str) -> NumberMatch:
        profile = ProfileStore(self._conn).current()
        if profile is None or profile.organisation_number is None:
            return NumberMatch.UNKNOWN
        same = _digits(profile.organisation_number) == _digits(theirs)
        return NumberMatch.SAME if same else NumberMatch.DIFFERENT


def _digits(number: str) -> str:
    """The ten digits, without the century or prefix that can come first."""
    return re.sub(r"\D", "", number)[-10:]


def _nothing_to_confirm() -> FortnoxError:
    return FortnoxError(
        409,
        "NOTHING_TO_CONFIRM",
        "det finns inget godkännande att bekräfta. Be om en länk med koppla_fortnox först",
    )
