"""A client that can only read from Fortnox (ADR 0018).

Every scope at Fortnox gives the right to write as well, so nothing on their side stops a
write. The transport does: it is below everything else, and refuses all but ``GET``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast

import httpx2

from my_accountant.fortnox import (
    FortnoxError,
    consent_revoked,
    license_missing,
    refused,
    unavailable,
)
from my_accountant.fortnox.ratelimit import SECONDS, RateLimiter

Transport = httpx2.BaseTransport

_HOST = "api.fortnox.se"
_ROOT = "/3/"
_PATH = re.compile(r"[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*")
_TIMEOUT = 60.0
_TRIES = 4
"""The first one, and three more when Fortnox asks us to wait."""

_NOT_LOGGED_IN = {2000310, 2000311, 2003275}
_NO_SCOPE = 2000663
_NO_LICENSE = {2001101, 2001103}


class NotReadOnly(RuntimeError):
    """Something other than reading from the API was stopped before it was sent."""


class ReadOnlyTransport(httpx2.BaseTransport):
    """Lets nothing through but ``GET`` to the API."""

    def __init__(self, inner: Transport) -> None:
        self._inner = inner

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        path = url.path
        if request.method != "GET":
            raise NotReadOnly(f"{request.method} till Fortnox är stoppat, appen får bara läsa")
        if (
            (url.scheme, url.host, url.port) != ("https", _HOST, None)
            or not path.startswith(_ROOT)
            or ".." in path.split("/")
        ):
            raise NotReadOnly("adressen är stoppad, appen får bara läsa från Fortnox API")
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


@dataclass(frozen=True, slots=True)
class Answer:
    content: bytes

    def json(self) -> Any:
        return json.loads(self.content)


def reading(transport: Transport | None) -> httpx2.Client:
    """The connection to the API that every ``FortnoxClient`` shares."""
    return httpx2.Client(
        transport=ReadOnlyTransport(transport or httpx2.HTTPTransport(trust_env=False)),
        trust_env=False,
        follow_redirects=False,
        timeout=_TIMEOUT,
    )


class FortnoxClient:
    """Reads one company."""

    def __init__(
        self,
        http: httpx2.Client,
        limiter: RateLimiter,
        sleep: Callable[[float], None],
        token: Callable[[], str],
        forget: Callable[[str], None],
    ) -> None:
        self._http = http
        self._limiter = limiter
        self._sleep = sleep
        self._token = token
        self._forget = forget

    def get(self, path: str, params: Mapping[str, str | int] | None = None) -> Answer:
        """Read ``path`` below the API, such as ``financialyears``, or raise ``FortnoxError``."""
        if not _PATH.fullmatch(path):
            raise ValueError("det är ingen adress i Fortnox API")
        token = self._token()
        response = self._read(path, params, token)
        if _not_logged_in(response):
            # The token can have stopped working early. A new one tells if it was only that.
            self._forget(token)
            response = self._read(path, params, self._token())
        if response.status_code != 200:
            raise _problem(response)
        return Answer(response.content)

    def _read(
        self, path: str, params: Mapping[str, str | int] | None, token: str
    ) -> httpx2.Response:
        headers = {"Authorization": f"Bearer {token}"}
        for attempt in range(_TRIES):
            if attempt:
                self._sleep(SECONDS)
            self._limiter.wait()
            try:
                response = self._http.get(
                    f"https://{_HOST}{_ROOT}{path}", params=params, headers=headers
                )
            except httpx2.HTTPError:
                # Without the cause, since it can carry the token.
                raise unavailable() from None
            if response.status_code != 429:
                return response
        raise unavailable()


def _not_logged_in(response: httpx2.Response) -> bool:
    return response.status_code == 401 or _code(response) in _NOT_LOGGED_IN


def _problem(response: httpx2.Response) -> FortnoxError:
    code = _code(response)
    if code in _NO_LICENSE:
        return license_missing()
    if code == _NO_SCOPE or _not_logged_in(response):
        return consent_revoked()
    if 400 <= response.status_code < 500:
        return refused(response.status_code)
    return unavailable()


def _code(response: httpx2.Response) -> int | None:
    """The number of the error. Fortnox does not always write its name the same way."""
    if response.status_code < 400:
        return None
    try:
        information: object = response.json()["ErrorInformation"]
        if not isinstance(information, dict):
            return None
        names = {name.lower(): value for name, value in cast("dict[str, Any]", information).items()}
        return int(names["code"])
    except (ValueError, TypeError, KeyError):
        return None
