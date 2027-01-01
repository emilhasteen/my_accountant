"""Access tokens from the login service (ADR 0012)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from threading import Lock
from time import monotonic
from typing import Any
from uuid import UUID

import jwt

from my_accountant.api.config import Settings
from my_accountant.api.errors import ApiError

_CLOCK_DIFFERENCE = 60
_METADATA = "/.well-known/oauth-protected-resource"


def _path(tenant_id: UUID | None) -> str:
    return f"/bolag/{tenant_id}/mcp" if tenant_id else "/alla-bolag/mcp"


def metadata_path(tenant_id: UUID | None) -> str:
    """Where a client reads how to log in, before it has a token."""
    return _METADATA + _path(tenant_id)


class TokenVerifier:
    """Says who a token belongs to. A token is only good for the address it was issued for.

    That is one company, or with ``None`` the common address of all companies (ADR 0021). The
    API of a company also takes a token of the common address, but only with a company key:
    whoever calls ``subject_in_api`` must check the key when it says that one is needed.
    """

    def __init__(self, settings: Settings) -> None:
        self.issuer = settings.auth_issuer
        self._base_url = settings.api_base_url
        self._keys = _Keys(settings.auth_jwks_url)

    def resource(self, tenant_id: UUID | None) -> str:
        """The address that a token must be issued for."""
        return self._base_url + _path(tenant_id)

    def metadata(self, tenant_id: UUID | None) -> dict[str, object]:
        """Where to log in (RFC 9728). It is the same whether or not the company exists."""
        return {
            "resource": self.resource(tenant_id),
            "authorization_servers": [self.issuer],
            "bearer_methods_supported": ["header"],
        }

    def subject(self, authorization: str | None, tenant_id: UUID | None) -> str:
        """The user behind an ``Authorization`` header, or a 401."""
        return self._claims(authorization, tenant_id, [self.resource(tenant_id)])["sub"]

    def subject_in_api(self, authorization: str | None, tenant_id: UUID) -> tuple[str, bool]:
        """As ``subject`` for the API of a company, and whether a company key is needed.

        It is for a token of the common address, which does not say which company it is about.
        """
        own = self.resource(tenant_id)
        claims = self._claims(authorization, tenant_id, [own, self.resource(None)])
        audience = claims["aud"]
        return claims["sub"], own not in ([audience] if isinstance(audience, str) else audience)

    def _claims(
        self, authorization: str | None, tenant_id: UUID | None, audience: Sequence[str]
    ) -> dict[str, Any]:
        scheme, _, token = (authorization or "").partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise self._login_needed(tenant_id, "du behöver logga in")
        try:
            return jwt.decode(
                token,
                self._keys.get(str(jwt.get_unverified_header(token).get("kid"))),
                algorithms=["RS256", "ES256"],
                issuer=self.issuer,
                audience=audience,
                leeway=_CLOCK_DIFFERENCE,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except (jwt.PyJWTError, ValueError):
            # Without the cause, since it can quote the token.
            raise self._login_needed(
                tenant_id, "inloggningen gäller inte, logga in igen", ', error="invalid_token"'
            ) from None

    def _login_needed(self, tenant_id: UUID | None, detail: str, error: str = "") -> ApiError:
        where = f"{self._base_url}{metadata_path(tenant_id)}"
        challenge = f'Bearer resource_metadata="{where}"{error}'
        return ApiError(401, "LOGIN_NEEDED", detail, {"WWW-Authenticate": challenge})


class _Keys:
    """The published keys of the login service.

    Known keys are used on while the service is down, so that valid tokens keep
    working. Failed attempts also count towards the pause between attempts, so
    that made-up key ids cannot tie up the API or the service.
    """

    FRESH = 5 * 60
    USABLE = 24 * 60 * 60
    PAUSE = 10

    def __init__(self, url: str) -> None:
        self._client = jwt.PyJWKClient(url, cache_jwk_set=False, timeout=5)
        self._lock = Lock()
        self._keys: Mapping[str, jwt.PyJWK] = {}
        self._fetched = float("-inf")
        self._tried = float("-inf")
        self._down = False

    def get(self, key_id: str) -> jwt.PyJWK:
        key = self._known(key_id, self.FRESH)
        if key is not None:
            return key
        # Whoever has a usable key does not wait for someone else's attempt.
        if self._lock.acquire(blocking=self._known(key_id, self.USABLE) is None):
            try:
                if monotonic() - self._tried >= self.PAUSE:
                    self._fetch()
            finally:
                self._lock.release()
        key = self._known(key_id, self.USABLE)
        if key is not None:
            return key
        if self._down:
            raise ApiError(503, "LOGIN_UNAVAILABLE", "inloggningstjänsten svarar inte, försök igen")
        raise jwt.InvalidKeyError("unknown key id")

    def _known(self, key_id: str, max_age: float) -> jwt.PyJWK | None:
        return self._keys.get(key_id) if monotonic() - self._fetched < max_age else None

    def _fetch(self) -> None:
        self._tried = monotonic()
        try:
            found = self._client.get_signing_keys()
        except (jwt.PyJWTError, OSError, ValueError):
            self._down = True
            return
        self._keys = {key.key_id: key for key in found if key.key_id}
        self._fetched = self._tried
        self._down = False
