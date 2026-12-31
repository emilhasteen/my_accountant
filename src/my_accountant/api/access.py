"""One request is one user, one company and one transaction.

Endpoints for a company are made with ``tenant_router``. Before an endpoint runs,
the login, the role and the idempotency key have been checked, and a repeated
request has already been answered.
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from anyio import CapacityLimiter
from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import contextmanager_in_threadpool, run_in_threadpool
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection, Engine, text

from my_accountant.api import idempotency
from my_accountant.api.errors import ApiError
from my_accountant.api.tokens import TokenVerifier
from my_accountant.db.rows import query_all
from my_accountant.db.session import tenant_session

CONNECTIONS = 15
"""Requests that use the database at the same time. The rest wait without holding a
thread, so copies of a slow request cannot keep it from finishing."""


KEY_HEADER = "Company-Key"
"""Which company a chat has chosen (ADR 0021)."""


class Role(StrEnum):
    MANAGER = "MANAGER"
    READER = "READER"

    @property
    def label(self) -> str:
        """The role in Swedish."""
        return {"MANAGER": "ansvarig", "READER": "läsare"}[self]


@dataclass(frozen=True, slots=True)
class Member:
    """The user of the request, in the company of the request."""

    tenant_id: UUID
    tenant_name: str
    subject: str
    """The user's id at the login service."""
    role: Role


class Access:
    """What every request for a company needs. There is one per application."""

    def __init__(self, engine: Engine, tokens: TokenVerifier) -> None:
        self.engine = engine
        self.tokens = tokens
        self.slots = CapacityLimiter(CONNECTIONS)


def current_member(request: Request) -> Member:
    return request.state.member


def tenant_connection(request: Request) -> Connection:
    """The transaction of the request. It is undone if the answer is an error."""
    return request.state.connection


def _documented(
    tenant_id: UUID,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> None:
    """Puts the company and the login in the OpenAPI document. They are already checked."""


def tenant_router(path: str) -> APIRouter:
    """A router for endpoints below ``/bolag/{tenant_id}``, such as ``/api/arenden``.

    Only writing methods can change anything, and they must answer with JSON or
    text, since the answer is saved. A ``GET`` reads in a read-only transaction.
    """
    return APIRouter(
        prefix="/bolag/{tenant_id:uuid}" + path,
        route_class=_TenantRoute,
        dependencies=[Depends(_documented)],
    )


def require_guarded(router: APIRouter) -> None:
    """Refuse routes without the checks, such as those of a plain router inside this one."""
    for route in router.routes:
        if not isinstance(route, _TenantRoute):
            raise ValueError(
                f"{getattr(route, 'path', 'en inlagd router')} saknar kontroll av inloggning"
            )


class _Undo(Exception):
    """Carries an error answer out of the transaction, so that it is undone."""

    def __init__(self, response: Response) -> None:
        self.response = response


class _TenantRoute(APIRoute):
    def __init__(self, path: str, endpoint: Callable[..., Any], **options: Any) -> None:
        if idempotency.WRITING & set(options.get("methods") or ()):
            options["openapi_extra"] = idempotency.OPENAPI | (options.get("openapi_extra") or {})
        super().__init__(path, endpoint, **options)

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        endpoint = super().get_route_handler()

        async def handle(request: Request) -> Response:
            access: Access = request.app.state.access
            tenant_id: UUID = request.path_params["tenant_id"]
            authorization = request.headers.get("Authorization")
            subject, needs_key = await run_in_threadpool(
                access.tokens.subject_in_api, authorization, tenant_id
            )
            body = await request.body()
            async with access.slots:
                try:
                    async with contextmanager_in_threadpool(
                        tenant_session(access.engine, tenant_id)
                    ) as conn:
                        response = await answer(request, conn, subject, needs_key, body)
                        if response.status_code >= 400:
                            raise _Undo(response)
                except _Undo as undo:
                    return undo.response
            return response

        async def answer(
            request: Request, conn: Connection, subject: str, needs_key: bool, body: bytes
        ) -> Response:
            issuer = request.app.state.access.tokens.issuer
            tenant_id: UUID = request.path_params["tenant_id"]
            member = await run_in_threadpool(_member, conn, tenant_id, issuer, subject)
            if needs_key:
                key = request.headers.get(KEY_HEADER)
                await run_in_threadpool(_require_key, conn, member, issuer, key)
            request.state.member = member
            request.state.connection = conn
            if request.method not in idempotency.WRITING:
                await run_in_threadpool(conn.execute, text("SET TRANSACTION READ ONLY"))
                return await endpoint(request)
            if member.role is not Role.MANAGER:
                raise ApiError(403, "READ_ONLY", "du kan läsa men inte ändra i det här bolaget")
            attempt = idempotency.Attempt.of(request, issuer, subject, body)
            saved = await run_in_threadpool(attempt.saved_answer, conn)
            if saved is not None:
                return saved
            response = await endpoint(request)
            if response.status_code < 400:
                await run_in_threadpool(attempt.save, conn, response)
            return response

        return handle


def _member(conn: Connection, tenant_id: UUID, issuer: str, subject: str) -> Member:
    found = query_all(
        conn,
        text(
            "SELECT t.name, m.role FROM members AS m JOIN tenants AS t USING (tenant_id)"
            " WHERE m.tenant_id = :tenant_id AND m.issuer = :issuer AND m.subject = :subject"
        ),
        tenant_id=tenant_id,
        issuer=issuer,
        subject=subject,
    )
    if not found:
        raise ApiError(
            403,
            "NOT_A_MEMBER",
            f"du har ingen roll i bolaget; ditt id hos inloggningstjänsten är {subject}",
        )
    return Member(tenant_id, found[0]["name"], subject, Role(found[0]["role"]))


def unknown_key() -> ApiError:
    """The same whether the key is made up, someone else's or for another company."""
    return ApiError(
        403,
        "UNKNOWN_COMPANY_KEY",
        "bolagskoden gäller inte. Fråga användaren vilket bolag chatten gäller och välj det med"
        " valj_bolag",
    )


def _require_key(conn: Connection, member: Member, issuer: str, key: str | None) -> None:
    """Refuse a key that the user did not get for the company of the transaction."""
    if not key:
        raise ApiError(
            403, "COMPANY_KEY_MISSING", "bolagskod saknas. Välj först bolag med valj_bolag"
        )
    found = query_all(
        conn,
        text(
            "SELECT expires_at FROM company_keys WHERE tenant_id = :tenant_id"
            " AND issuer = :issuer AND subject = :subject AND key = :key"
        ),
        tenant_id=member.tenant_id,
        issuer=issuer,
        subject=member.subject,
        key=key,
    )
    if not found:
        raise unknown_key()
    if found[0]["expires_at"] <= datetime.now(UTC):
        raise ApiError(
            403,
            "COMPANY_KEY_EXPIRED",
            f"bolagskoden för {member.tenant_name} har gått ut. Fråga användaren om chatten"
            " fortfarande gäller det bolaget och välj det igen med valj_bolag",
        )
