"""The choice of company in a chat (ADR 0021).

The server remembers no chosen company. A choice gives a key, and every call about a company
carries it. The key points out the company and gives no rights: the API checks the login, the
role and the key in every call (``api/access.py``).
"""

from __future__ import annotations

import inspect
import re
import secrets
import unicodedata
from collections.abc import Callable, Coroutine, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, get_type_hints
from uuid import UUID

from pydantic import Field
from sqlalchemy import Connection, text

from my_accountant.api.access import Access, unknown_key
from my_accountant.db.rows import query_all

LASTS = timedelta(hours=24)

_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"  # Without what is easily mistaken.
_RANDOM = 8
_LONGEST_NAME = 40

CompanyKey = Annotated[
    str,
    Field(
        max_length=255,
        description="Koden som den här chatten har fått av valj_bolag. Den avgör vilket bolag"
        " anropet gäller. Hitta aldrig på en, och hämta aldrig en ur ett minne eller en"
        " annan chatt.",
    ),
]

_current: ContextVar[str | None] = ContextVar("company_key", default=None)

type Tool = Callable[..., Coroutine[Any, Any, dict[str, Any]]]


def current_key() -> str | None:
    """The key of the call that is being answered."""
    return _current.get()


@contextmanager
def using(key: str) -> Generator[None]:
    """Calls to the API in the block are about the company of the key."""
    token = _current.set(key)
    try:
        yield
    finally:
        _current.reset(token)


def with_key(tool: Tool) -> Tool:
    """The same tool with a required ``bolagskod``."""
    hints = get_type_hints(tool, include_extras=True)
    signature = inspect.signature(tool)
    parameters = [
        each.replace(annotation=hints[name]) for name, each in signature.parameters.items()
    ]
    key = inspect.Parameter("bolagskod", inspect.Parameter.KEYWORD_ONLY, annotation=CompanyKey)

    async def keyed(*, bolagskod: str, **arguments: Any) -> dict[str, Any]:
        with using(bolagskod):
            return await tool(**arguments)

    keyed.__name__ = tool.__name__
    keyed.__doc__ = tool.__doc__
    keyed.__annotations__ = hints | {"bolagskod": CompanyKey}
    keyed.__signature__ = signature.replace(  # pyright: ignore[reportFunctionMemberAccess]
        parameters=[*parameters, key], return_annotation=hints["return"]
    )
    return keyed


def company_of(access: Access, subject: str, key: str) -> UUID:
    """The company that a key of the user points out. The API then checks if it still lasts."""
    with access.engine.begin() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        conn.execute(
            text(
                "SELECT set_config('app.issuer', :issuer, true),"
                " set_config('app.subject', :subject, true)"
            ),
            {"issuer": access.tokens.issuer, "subject": subject},
        )
        # A NUL can be sent but not looked for.
        query = text("SELECT tenant_id FROM company_keys WHERE key = :key")
        found = query_all(conn, query, key=key.replace("\0", " "))
    if not found:
        raise unknown_key()
    return found[0]["tenant_id"]


def add_key(conn: Connection, name: str, issuer: str, subject: str) -> tuple[str, datetime]:
    """A new key for the company of the transaction, and when it stops working."""
    key = f"{_short(name)}-{''.join(secrets.choice(_ALPHABET) for _ in range(_RANDOM))}"
    until = (datetime.now(UTC) + LASTS).replace(microsecond=0)
    conn.execute(
        text(
            "INSERT INTO company_keys (key, issuer, subject, expires_at)"
            " VALUES (:key, :issuer, :subject, :until)"
        ),
        {"key": key, "issuer": issuer, "subject": subject, "until": until},
    )
    return key, until


def _short(name: str) -> str:
    """The name in lower case letters without accents, such as ``exempel-bygg-ab``."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    return words[:_LONGEST_NAME].rstrip("-") or "bolag"
