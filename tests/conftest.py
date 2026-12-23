"""Shared fixtures. The database starts only for the tests that ask for it."""

from __future__ import annotations

import json
import threading
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx2
import jwt
import pytest
from alembic import command
from alembic.config import Config
from anyio.from_thread import BlockingPortal, start_blocking_portal
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from jwt.algorithms import RSAAlgorithm
from mcp.client import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent, Tool
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import URL, make_url
from testcontainers.community.postgres import PostgresContainer

from my_accountant.api import members
from my_accountant.api.access import Role
from my_accountant.api.config import Settings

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


class Login:
    """A login service that publishes its key and hands out tokens."""

    issuer = "https://login.example/"
    base_url = "https://bok.example"

    def __init__(self, host: str = "127.0.0.1") -> None:
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(RSAAlgorithm.to_jwk(self._key.public_key()))
        answer = json.dumps({"keys": [{**jwk, "kid": "k", "use": "sig"}]}).encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer((host, 0), Handler)
        self.jwks_url = f"http://127.0.0.1:{self.server.server_port}/keys"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def token(self, tenant_id: UUID, subject: str) -> str:
        """A token for one company."""
        claims = {
            "iss": self.issuer,
            "sub": subject,
            "aud": f"{self.base_url}/bolag/{tenant_id}/mcp",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        }
        return jwt.encode(claims, self._key, "RS256", {"kid": "k"})


@pytest.fixture(scope="session")
def login_service() -> Iterator[Login]:
    service = Login()
    yield service
    service.server.shutdown()


EMIL = "login|emil"
AUDITOR = "login|revisorn"


class ToolFailed(Exception):
    """An error that Claude gets to read."""

    def __init__(self, answer: str) -> None:
        super().__init__(answer)
        # The SDK puts "Error executing tool <name>: " in front.
        _, start, rest = answer.partition(": {")
        self.problem: dict[str, Any] = json.loads("{" + rest) if start else {}


@dataclass
class Server:
    """The running application."""

    db: Database
    login: Login
    app: FastAPI
    portal: BlockingPortal

    def role(self, tenant_id: UUID, subject: str, role: Role) -> None:
        with self.db.owner.begin() as conn:
            members.add(conn, tenant_id, self.login.issuer, subject, role)

    def http(self, token: str | None) -> httpx2.AsyncClient:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        transport = httpx2.ASGITransport(self.app)
        return httpx2.AsyncClient(
            transport=transport, base_url=self.login.base_url, headers=headers
        )


@contextmanager
def running(db: Database, login: Login) -> Generator[Server]:
    """The application, reached as Claude reaches it."""
    from my_accountant.mcp.server import create_app

    settings = Settings(login.issuer, login.jwks_url, login.base_url, "postgresql+psycopg://-")
    app = create_app(settings, db.app)
    with (
        start_blocking_portal() as portal,
        portal.wrap_async_context_manager(app.router.lifespan_context(app)),
    ):
        yield Server(db, login, app, portal)


@dataclass
class Claude:
    """A chat that is connected to one company as one user, with the client of the MCP SDK."""

    server: Server
    tenant_id: UUID
    subject: str = EMIL
    protocol: str = "2026-07-28"
    calls: int = field(default=0, init=False)

    def tools(self) -> list[Tool]:
        async def tools(client: Client) -> list[Tool]:
            return (await client.list_tools()).tools

        return self._ask(tools)

    def instructions(self) -> str:
        async def instructions(client: Client) -> str:
            return client.instructions or ""

        return self._ask(instructions)

    def use(self, tool: str, **arguments: object) -> dict[str, Any]:
        """The answer of a tool, or ``ToolFailed``."""

        async def use(client: Client) -> CallToolResult:
            return await client.call_tool(tool, arguments)

        result: CallToolResult = self._ask(use)
        [content] = result.content
        assert isinstance(content, TextContent)
        if result.is_error:
            raise ToolFailed(content.text)
        return json.loads(content.text)

    def change(self, tool: str, **arguments: object) -> dict[str, Any]:
        """Use a writing tool with a new ``anrop_id``."""
        self.calls += 1
        return self.use(tool, anrop_id=f"{id(self)}-{self.calls}", **arguments)

    def _ask(self, question: Any) -> Any:
        async def ask() -> Any:
            token = self.server.login.token(self.tenant_id, self.subject)
            url = f"{self.server.login.base_url}/bolag/{self.tenant_id}/mcp"
            mode = "legacy" if self.protocol == "2025-11-25" else "auto"
            async with (
                self.server.http(token) as http,
                Client(streamable_http_client(url, http_client=http), mode=mode) as client,
            ):
                assert client.protocol_version == self.protocol
                return await question(client)

        return self.server.portal.call(ask)
