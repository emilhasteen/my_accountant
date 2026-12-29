"""Adding addresses at the login service, so that Claude can log in to a new company.

This is the only file that knows which service it is (ADR 0012). What Auth0 needs is an API
with the address as its identifier, and a permission for third parties such as Claude.
"""

from __future__ import annotations

from typing import Any

import httpx2

from my_accountant.api.errors import ApiError

_TIMEOUT = 10.0
_NAME_LENGTH = 200


class Auth0:
    """The Management API, with a key that may create APIs and permissions."""

    def __init__(self, url: str, client_id: str, client_secret: str) -> None:
        self._url = url
        self._client_id = client_id
        self._client_secret = client_secret

    def add_address(self, address: str, name: str) -> None:
        """Let users log in to the address from Claude. What is already done is left as it is."""
        try:
            with httpx2.Client(base_url=self._url, timeout=_TIMEOUT) as client:
                client.headers["Authorization"] = f"Bearer {self._token(client)}"
                self._add_api(client, address, name)
                self._let_claude_in(client, address)
        except (httpx2.HTTPError, ValueError):
            # Without the cause, since it can quote the key.
            raise _unavailable() from None

    def _token(self, client: httpx2.Client) -> str:
        response = client.post(
            "oauth/token",
            json={
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
                "audience": f"{self._url}api/v2/",
            },
        )
        if response.status_code in (401, 403):
            raise _refused("nyckeln, kontrollera AUTH_ADMIN_CLIENT_ID och AUTH_ADMIN_CLIENT_SECRET")
        return _content(response, "nyckeln")["access_token"]

    def _add_api(self, client: httpx2.Client, address: str, name: str) -> None:
        path = "api/v2/resource-servers"
        # The service refuses names with angle brackets.
        shown = name.replace("<", "").replace(">", "")[:_NAME_LENGTH] or address
        api = {"identifier": address, "name": shown, "signing_alg": "RS256"}
        response = client.post(path, json=api)
        if response.status_code == 409:
            found = _content(client.get(path, params={"identifiers": address}), "adressen")
            if not any(api["signing_alg"] == "RS256" for api in found):
                raise _refused("adressen, som redan finns där med andra inställningar")
        elif response.status_code == 403 and "too_many_entities" in response.text:
            raise ApiError(
                409,
                "LOGIN_LIMIT_REACHED",
                "inloggningstjänstens gräns för antalet adresser är nådd, så inget bolag är"
                " skapat. Ta bort en adress som inte används eller byt abonnemang där",
            )
        else:
            _content(response, "adressen")

    def _let_claude_in(self, client: httpx2.Client, address: str) -> None:
        path = "api/v2/client-grants"
        who = {"audience": address, "default_for": "third_party_clients", "subject_type": "user"}
        response = client.post(path, json={**who, "allow_all_scopes": True})
        if response.status_code != 409:
            _content(response, "behörigheten för Claude")
            return
        found = _content(client.get(path, params=who), "behörigheten för Claude")
        if not any(grant.get("allow_all_scopes") for grant in found):
            raise _refused("behörigheten för Claude, som redan finns med andra inställningar")


def _content(response: httpx2.Response, what: str) -> Any:
    if response.status_code == 429 or response.status_code >= 500:
        raise _unavailable()
    if not response.is_success:
        raise _refused(f"{what} (svar {response.status_code})")
    return response.json()


def _unavailable() -> ApiError:
    return ApiError(
        503,
        "LOGIN_UNAVAILABLE",
        "inloggningstjänsten svarar inte, så inget bolag är skapat. Försök igen med samma anrop_id",
    )


def _refused(what: str) -> ApiError:
    return ApiError(502, "LOGIN_REFUSED", f"inloggningstjänsten godtog inte {what}")
