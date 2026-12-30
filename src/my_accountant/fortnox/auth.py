"""Logging in to Fortnox. The only file that sends anything but ``GET`` (ADR 0018).

It only reaches the login. Tokens are kept in memory, and never leave this package.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from threading import Lock
from typing import Any
from urllib.parse import urlencode

import httpx2

from my_accountant.fortnox import (
    consent_revoked,
    license_missing,
    not_configured,
    unavailable,
    wrong_key,
)

_LOGIN = "https://apps.fortnox.se/oauth-v1/"
_SCOPES = ("bookkeeping", "settings", "connectfile", "companyinformation")
_TIMEOUT = 15.0
_MARGIN = 60
"""A token is replaced this many seconds before it runs out."""


@dataclass(frozen=True, slots=True)
class FortnoxSettings:
    """The keys of the application at Fortnox. The application starts without them."""

    client_id: str
    client_secret: str = field(repr=False)
    """It must never reach a log or an answer."""

    @property
    def missing(self) -> tuple[str, ...]:
        """The names of the settings that are not made."""
        values = {
            "FORTNOX_CLIENT_ID": self.client_id,
            "FORTNOX_CLIENT_SECRET": self.client_secret,
        }
        return tuple(name for name, value in values.items() if not value)

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> FortnoxSettings:
        names = ("FORTNOX_CLIENT_ID", "FORTNOX_CLIENT_SECRET")
        return cls(*(environ.get(name, "").strip() for name in names))


@dataclass(frozen=True, slots=True)
class _Token:
    value: str = field(repr=False)
    good_until: float


class Login:
    """Links for the user to approve, and tokens for the companies that are approved."""

    def __init__(
        self,
        settings: FortnoxSettings,
        transport: httpx2.BaseTransport | None,
        clock: Callable[[], float],
    ) -> None:
        self._settings = settings
        self._clock = clock
        self._http = httpx2.Client(
            transport=transport, trust_env=False, follow_redirects=False, timeout=_TIMEOUT
        )
        self._tokens: dict[int, _Token] = {}
        self._locks: defaultdict[int, Lock] = defaultdict(Lock)

    def link(self, state: str, redirect_uri: str) -> str:
        """Where the user approves that the application reads a company."""
        self._require_settings()
        query = {
            "client_id": self._settings.client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(_SCOPES),
            "state": state,
            "access_type": "offline",
            "account_type": "service",
            "response_type": "code",
        }
        return f"{_LOGIN}auth?{urlencode(query)}"

    def exchange(self, code: str, redirect_uri: str) -> str:
        """A token for the company that was just approved."""
        form = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri}
        return self._fetch(form).value

    def token(self, tenant_id: int) -> str:
        """A token for a company, by its ``TenantId`` at Fortnox."""
        with self._locks[tenant_id]:
            token = self._tokens.get(tenant_id)
            if token is None or token.good_until <= self._clock():
                form = {"grant_type": "client_credentials"}
                token = self._fetch(form, {"TenantId": str(tenant_id)})
                self._tokens[tenant_id] = token
            return token.value

    def forget(self, tenant_id: int, token: str | None = None) -> None:
        """Do not use the token again. With ``token`` only if it is still that one."""
        with self._locks[tenant_id]:
            saved = self._tokens.get(tenant_id)
            if saved is not None and token in (None, saved.value):
                del self._tokens[tenant_id]

    def _require_settings(self) -> None:
        if self._settings.missing:
            raise not_configured(self._settings.missing)

    def _fetch(self, form: Mapping[str, str], headers: Mapping[str, str] | None = None) -> _Token:
        self._require_settings()
        key = (self._settings.client_id, self._settings.client_secret)
        try:
            response = self._http.post(f"{_LOGIN}token", data=form, headers=headers, auth=key)
            answer: dict[str, Any] = (
                response.json() if response.status_code in (200, 400, 401, 403) else {}
            )
            if response.status_code == 200:
                lifetime = int(answer.get("expires_in", 0))
                return _Token(str(answer["access_token"]), self._clock() + lifetime - _MARGIN)
            problem = str(answer.get("error", ""))
        except (httpx2.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            # Without the cause, since it can quote the key.
            raise unavailable() from None
        if problem in ("invalid_client", "unauthorized_client"):
            raise wrong_key()
        if "license" in problem:
            raise license_missing()
        if problem == "invalid_grant":
            raise consent_revoked()
        raise unavailable()
