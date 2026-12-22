"""Access tokens from the login service (ADR 0012)."""

from __future__ import annotations

from uuid import UUID

import jwt

from my_accountant.api.config import Settings
from my_accountant.api.errors import ApiError

_CLOCK_DIFFERENCE = 60
_METADATA = "/.well-known/oauth-protected-resource"


class TokenVerifier:
    """Says who a token belongs to. A token is only good for the company it was issued for."""

    def __init__(self, settings: Settings) -> None:
        self.issuer = settings.auth_issuer
        self._base_url = settings.api_base_url
        self._keys = jwt.PyJWKClient(settings.auth_jwks_url, timeout=5)

    def resource(self, tenant_id: UUID) -> str:
        """The address that a token for the company must be issued for."""
        return f"{self._base_url}/bolag/{tenant_id}/mcp"

    def metadata(self, tenant_id: UUID) -> dict[str, object]:
        """Where to log in (RFC 9728). It is the same whether or not the company exists."""
        return {
            "resource": self.resource(tenant_id),
            "authorization_servers": [self.issuer],
            "bearer_methods_supported": ["header"],
        }

    def subject(self, authorization: str | None, tenant_id: UUID) -> str:
        """The user behind an ``Authorization`` header, or a 401."""
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise self._login_needed(tenant_id, "du behöver logga in")
        try:
            claims = jwt.decode(
                token.strip(),
                self._keys.get_signing_key_from_jwt(token.strip()),
                algorithms=["RS256", "ES256"],
                issuer=self.issuer,
                audience=self.resource(tenant_id),
                leeway=_CLOCK_DIFFERENCE,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
        except jwt.PyJWKClientConnectionError:
            raise ApiError(
                503, "LOGIN_UNAVAILABLE", "inloggningstjänsten svarar inte, försök igen"
            ) from None
        except (jwt.PyJWTError, ValueError):
            # Without the cause, since it can quote the token.
            raise self._login_needed(
                tenant_id, "inloggningen gäller inte, logga in igen", ', error="invalid_token"'
            ) from None
        return claims["sub"]

    def _login_needed(self, tenant_id: UUID, detail: str, error: str = "") -> ApiError:
        where = f"{self._base_url}{_METADATA}/bolag/{tenant_id}/mcp"
        challenge = f'Bearer resource_metadata="{where}"{error}'
        return ApiError(401, "LOGIN_NEEDED", detail, {"WWW-Authenticate": challenge})
