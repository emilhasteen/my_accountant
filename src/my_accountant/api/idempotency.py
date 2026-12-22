"""A writing request that is sent again gets the first answer instead of a second change."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any

from fastapi import Request, Response
from sqlalchemy import Connection, text

from my_accountant.api.errors import ApiError
from my_accountant.db.rows import query_all

WRITING = frozenset({"POST", "PUT", "PATCH", "DELETE"})

_HEADER = "Idempotency-Key"
_USABLE = re.compile(r"[!-~]{1,255}")

OPENAPI: dict[str, Any] = {
    "parameters": [
        {
            "name": _HEADER,
            "in": "header",
            "required": True,
            "schema": {"type": "string", "pattern": f"^{_USABLE.pattern}$"},
        }
    ]
}


@dataclass(frozen=True, slots=True)
class Attempt:
    """A writing request. The key is the user's own, in the company of the transaction."""

    issuer: str
    subject: str
    key: str
    fingerprint: str
    """Tells whether another request with the same key asks for the same thing."""

    @classmethod
    def of(cls, request: Request, issuer: str, subject: str, body: bytes) -> Attempt:
        key = request.headers.get(_HEADER, "").strip()
        if not key:
            raise ApiError(400, "IDEMPOTENCY_KEY_MISSING", f"anropet saknar {_HEADER}")
        if not _USABLE.fullmatch(key):
            raise ApiError(
                400,
                "IDEMPOTENCY_KEY_INVALID",
                f"{_HEADER} får ha högst 255 tecken, utan blanksteg och å, ä och ö",
            )
        # As it was routed. ``request.url`` would make some different addresses alike.
        query = request.scope["query_string"].decode("latin-1")
        target = json.dumps([request.method, request.scope["path"], query]).encode()
        return cls(issuer, subject, key, hashlib.sha256(target + b"\n" + body).hexdigest())

    def saved_answer(self, conn: Connection) -> Response | None:
        """The answer to an earlier copy of the request.

        A copy that is being carried out right now is waited for: the lock is held
        until its transaction ends.
        """
        name = json.dumps([self.issuer, self.subject, self.key])
        conn.execute(
            text(
                "SELECT pg_advisory_xact_lock(hashtextextended("
                "'request ' || current_setting('app.tenant_id') || :name, 0))"
            ),
            {"name": name},
        )
        found = query_all(
            conn,
            text(
                "SELECT * FROM idempotent_requests"
                " WHERE issuer = :issuer AND subject = :subject AND key = :key"
            ),
            issuer=self.issuer,
            subject=self.subject,
            key=self.key,
        )
        if not found:
            return None
        if found[0]["fingerprint"] != self.fingerprint:
            raise ApiError(
                422, "IDEMPOTENCY_KEY_REUSED", f"{_HEADER} är redan använd för ett annat anrop"
            )
        return Response(found[0]["body"], found[0]["status"], found[0]["headers"])

    def save(self, conn: Connection, response: Response) -> None:
        """Keep the answer, in the same transaction as the change it is about."""
        headers = {k: v for k, v in response.headers.items() if k != "content-length"}
        conn.execute(
            text(
                "INSERT INTO idempotent_requests"
                " (issuer, subject, key, fingerprint, status, headers, body)"
                " VALUES (:issuer, :subject, :key, :fingerprint, :status,"
                " CAST(:headers AS jsonb), :body)"
            ),
            {
                "issuer": self.issuer,
                "subject": self.subject,
                "key": self.key,
                "fingerprint": self.fingerprint,
                "status": response.status_code,
                "headers": json.dumps(headers),
                "body": bytes(response.body).decode(),
            },
        )
