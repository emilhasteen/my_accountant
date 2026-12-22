"""What the API must be told before it can start."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass


class MissingSettings(RuntimeError):
    """The API does not start half configured, above all not without a login service."""


@dataclass(frozen=True, slots=True)
class Settings:
    auth_issuer: str
    """The login service, exactly as it names itself in its tokens."""
    auth_jwks_url: str
    """Where the login service publishes its keys."""
    api_base_url: str
    """The public address of the API, without a trailing slash."""
    database_url: str

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> Settings:
        names = ("AUTH_ISSUER", "AUTH_JWKS_URL", "API_BASE_URL", "DATABASE_URL")
        values = [environ.get(name, "").strip() for name in names]
        missing = [name for name, value in zip(names, values, strict=True) if not value]
        if missing:
            raise MissingSettings(f"API:t kan inte starta, det saknas: {', '.join(missing)}")
        issuer, jwks_url, base_url, database_url = values
        return cls(issuer, jwks_url, base_url.rstrip("/"), database_url)
