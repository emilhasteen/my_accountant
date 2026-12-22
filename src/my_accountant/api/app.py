"""The application. Start it with ``uvicorn --factory my_accountant.api.app:create``."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator, Iterable
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text

from my_accountant.api import errors
from my_accountant.api.access import (
    CONNECTIONS,
    Access,
    Member,
    current_member,
    require_guarded,
    tenant_router,
)
from my_accountant.api.config import Settings
from my_accountant.api.tokens import TokenVerifier


class UnsafeDatabase(RuntimeError):
    """The database role of the API can do more than it may."""


class Me(BaseModel):
    bolag: str
    roll: str


def create() -> FastAPI:
    """The application as configured by the environment."""
    settings = Settings.from_env(os.environ)
    # Error messages must not carry what is in the books to the log.
    engine = create_engine(
        settings.database_url, pool_size=CONNECTIONS, max_overflow=0, hide_parameters=True
    )
    return create_app(settings, engine)


def create_app(settings: Settings, engine: Engine, routers: Iterable[APIRouter] = ()) -> FastAPI:
    """``engine`` logs in with the role ``app``. ``routers`` come from ``tenant_router``."""

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        await run_in_threadpool(_refuse_powerful_role, engine)
        yield

    app = FastAPI(title="my_accountant", openapi_url=None, lifespan=lifespan)
    tokens = TokenVerifier(settings)
    app.state.access = Access(engine, tokens)
    errors.install(app)

    @app.get("/halsa")
    def health() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        return {"status": "ok"}

    @app.get("/.well-known/oauth-protected-resource/bolag/{tenant_id:uuid}/mcp")
    def metadata(tenant_id: UUID) -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        return tokens.metadata(tenant_id)

    for router in (_me, *routers):
        require_guarded(router)
        app.include_router(router)
    return app


def _refuse_powerful_role(engine: Engine) -> None:
    """Row level security only keeps companies apart for a role that cannot bypass it."""
    query = text(
        "SELECT rolsuper OR rolbypassrls OR has_table_privilege('members', 'INSERT')"
        " FROM pg_roles WHERE rolname = current_user"
    )
    with engine.connect() as conn:
        if conn.execute(query).scalar_one():
            raise UnsafeDatabase("API:t ska logga in i databasen med rollen app, inte som ägare")


_me = tenant_router("/api")


@_me.get("/mig")
def me(member: Annotated[Member, Depends(current_member)]) -> Me:
    """Which company this is, and what the user may do in it."""
    return Me(bolag=member.tenant_name, roll=member.role.label)
