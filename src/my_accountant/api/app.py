"""The application. Start it with ``uvicorn --factory my_accountant.api.app:create``."""

from __future__ import annotations

import os
from collections.abc import Iterable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine

from my_accountant.api import errors
from my_accountant.api.access import (
    CONNECTIONS,
    Access,
    Member,
    current_member,
    tenant_router,
)
from my_accountant.api.config import Settings
from my_accountant.api.tokens import TokenVerifier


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
    app = FastAPI(title="my_accountant", docs_url=None, redoc_url=None)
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
        app.include_router(router)
    return app


_me = tenant_router("/api")


@_me.get("/mig")
def me(member: Annotated[Member, Depends(current_member)]) -> Me:
    """Which company this is, and what the user may do in it."""
    return Me(bolag=member.tenant_name, roll=member.role.label)
