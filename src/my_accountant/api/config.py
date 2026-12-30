"""What the API must be told before it can start."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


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


@dataclass(frozen=True, slots=True)
class CreationSettings:
    """What it takes to create a company from Claude (ADR 0017). The API starts without it."""

    creators: frozenset[str]
    """Those who may create companies, by their id at the login service."""
    login_url: str
    client_id: str
    client_secret: str = field(repr=False)
    """Gives full control of the login service. It must never reach a log or an answer."""

    @property
    def missing(self) -> tuple[str, ...]:
        """The names of the settings that are not made."""
        values = {
            "AUTH_ADMIN_CLIENT_ID": self.client_id,
            "AUTH_ADMIN_CLIENT_SECRET": self.client_secret,
        }
        return tuple(name for name, value in values.items() if not value)

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> CreationSettings:
        creators = (subject.strip() for subject in environ.get("FAR_SKAPA_BOLAG", "").split(","))
        names = ("AUTH_ISSUER", "AUTH_ADMIN_CLIENT_ID", "AUTH_ADMIN_CLIENT_SECRET")
        return cls(frozenset(filter(None, creators)), *(environ.get(n, "").strip() for n in names))


def sync_database_url(environ: Mapping[str, str]) -> str:
    """Where the fetch from Fortnox logs in, with the role ``sync``. Empty when it is not set.

    Nothing else may use it, since it can change the copy. The API starts without it.
    """
    return environ.get("DATABASE_SYNC_URL", "").strip()
