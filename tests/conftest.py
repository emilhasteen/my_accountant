"""Shared fixtures. The database starts only for the tests that ask for it."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from testcontainers.community.postgres import PostgresContainer

ROOT = Path(__file__).parent.parent
IMAGE = "postgres:17-alpine"


@dataclass(frozen=True)
class Database:
    """A migrated database, reached as each role the application has."""

    owner: Engine
    """A superuser. Only for setting up tenants, never for the behaviour under test."""
    app: Engine
    sync: Engine

    def new_tenant(self) -> UUID:
        tenant_id = uuid4()
        with self.owner.begin() as conn:
            conn.execute(
                text("INSERT INTO tenants (tenant_id, name) VALUES (:id, 'Testbolaget')"),
                {"id": tenant_id},
            )
        return tenant_id


def _login(owner: Engine, url: URL, role: str) -> Engine:
    """An engine for a login that has the role and nothing else."""
    user = f"{role}_login"
    with owner.begin() as conn:
        conn.execute(text(f"CREATE ROLE {user} LOGIN PASSWORD 'test' IN ROLE {role}"))
    return create_engine(url.set(username=user, password="test"))


@pytest.fixture(scope="session")
def db() -> Iterator[Database]:
    try:
        container = PostgresContainer(IMAGE, driver="psycopg").start()
    except Exception as err:
        pytest.fail(f"Databastesterna behöver Docker: starta det och kör igen ({err})")
    try:
        url = make_url(container.get_connection_url())
        owner = create_engine(url)
        config = Config(ROOT / "alembic.ini")
        with owner.begin() as conn:
            config.attributes["connection"] = conn
            command.upgrade(config, "head")
        engines = Database(owner, _login(owner, url, "app"), _login(owner, url, "sync"))
        yield engines
        for engine in (engines.owner, engines.app, engines.sync):
            engine.dispose()
    finally:
        container.stop()
