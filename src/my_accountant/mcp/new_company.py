"""A new, empty company with its first manager (ADR 0017).

The address is added at the login service first and the company in the database last, so a
company never exists that no one can log in to. The id of the company follows from the user
and the id of the call. The same call sent again therefore goes on where it ended.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID, uuid5

from anyio import Lock
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text

from my_accountant.api.access import Access
from my_accountant.api.config import CreationSettings
from my_accountant.api.errors import ApiError
from my_accountant.api.login_service import Auth0
from my_accountant.db.rows import query_all
from my_accountant.db.session import tenant_session

ONE_AT_A_TIME = Lock()

_COMPANIES = UUID("5a0f4a3e-5f0b-4a5e-9c53-0d0a3b6f7c11")
_NEXT_STEPS = (
    "Öppna Customize > Connectors i Claude och lägg till en egen anslutning med adressen.",
    "Logga in som vanligt.",
    "Slå på den nya anslutningen i en ny chatt och be Claude visa bolagets uppgifter"
    " (visa_bolagsuppgifter). Då kommer frågorna om momsperiod, räkenskapsår och annat.",
)


def _tidy(name: str) -> str:
    if not name.strip() or not name.isprintable():
        raise ValueError("bolaget behöver ett namn på en rad")
    return " ".join(name.split())


Name = Annotated[str, Field(max_length=200, description="Bolagets namn."), AfterValidator(_tidy)]


class NewCompany(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name = Field(alias="namn")


def settings() -> CreationSettings:
    return CreationSettings.from_env(os.environ)


@dataclass(frozen=True, slots=True)
class Creator:
    """A user who wants a new company."""

    access: Access
    settings: CreationSettings
    subject: str

    def create(self, name: str, key: str) -> dict[str, Any]:
        self._require_permission()
        issuer = self.access.tokens.issuer
        tenant_id = uuid5(_COMPANIES, json.dumps([issuer, self.subject, key]))
        own = self._own_companies()
        if tenant_id in own:
            return self._answer(tenant_id, own[tenant_id], name)
        for existing in own.values():
            if " ".join(existing.split()).casefold() == name.casefold():
                raise ApiError(409, "COMPANY_EXISTS", f"du har redan en roll i bolaget {existing}")
        login = Auth0(self.settings.login_url, self.settings.client_id, self.settings.client_secret)
        login.add_address(self.access.tokens.resource(tenant_id), name)
        with tenant_session(self.access.engine, tenant_id) as conn:
            conn.execute(
                text("SELECT create_company(:name, :issuer, :subject)"),
                {"name": name, "issuer": issuer, "subject": self.subject},
            )
            found = self._name(conn)
        if found is None:
            raise ApiError(
                409, "COMPANY_EXISTS", "bolaget är redan skapat, men du har ingen roll i det längre"
            )
        return self._answer(tenant_id, found, name)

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

    def _answer(self, tenant_id: UUID, name: str, asked: str) -> dict[str, Any]:
        if name != asked:
            raise ApiError(
                422, "IDEMPOTENCY_KEY_REUSED", "anrop_id är redan använt för ett annat bolag"
            )
        address = self.access.tokens.resource(tenant_id)
        return {"bolag": name, "adress": address, "nasta_steg": list(_NEXT_STEPS)}
