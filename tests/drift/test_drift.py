"""Acceptance tests for the server, bound to specs/drift/server.feature.

They run the same scripts and containers as the server, with a login service, a storage
and a monitoring service that belong to the tests.
"""

from __future__ import annotations

import importlib
import json
import os
import runpy
import shutil
import socket
import ssl
import subprocess
import threading
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cached_property
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import boto3
import httpx2
import pytest
from anyio.from_thread import start_blocking_portal
from conftest import EMIL, ROOT, Claude, Login, Server, ToolFailed
from moto.server import ThreadedMotoServer
from pytest_bdd import given, parsers, scenarios, then, when

scenarios("drift/server.feature")

# It has no type information.
pyrage: Any = importlib.import_module("pyrage")

BUCKET = "kopior"
NOTE = "Frågat hotellet om en kopia"
HOST = "host.docker.internal"


class Monitor:
    """A monitoring service that remembers the signals it gets."""

    def __init__(self) -> None:
        self.signals: list[str] = []
        signals = self.signals

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                signals.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.server.server_port}{path}"


class Machine:
    """A checkout of the repository on a server of its own."""

    def __init__(self, folder: Path, settings: dict[str, str]) -> None:
        self.folder = folder
        self.project = f"boktest-{uuid4().hex[:8]}"
        self.settings = settings
        files = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        for name in files.stdout.splitlines():
            if (ROOT / name).is_file():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, folder / name)
        lines = [f"{name}={value}" for name, value in settings.items()]
        (folder / "drift/.env").write_text("\n".join(lines) + "\n")

    def run(
        self, *command: str, stdin: bytes = b"", **environ: str
    ) -> subprocess.CompletedProcess[bytes]:
        """Run a command in ``drift/``, whatever comes of it."""
        environment = {
            **os.environ,
            "COMPOSE_PROJECT_NAME": self.project,
            "COMPOSE_FILE": "compose.yaml:../tests/drift/compose.test.yaml",
            "TEST_PORT": self.settings["ADRESS"].partition(":")[2],
            "TEST_CA": os.environ.get("SSL_CERT_FILE", "/dev/null"),
            "NO_PROXY": "localhost,127.0.0.1",
            **environ,
        }
        return subprocess.run(
            command, cwd=self.folder / "drift", input=stdin, env=environment, capture_output=True
        )

    def do(self, *command: str, stdin: bytes = b"", **environ: str) -> bytes:
        """Run a command that is expected to work."""
        done = self.run(*command, stdin=stdin, **environ)
        assert done.returncode == 0, (done.stdout + done.stderr).decode()[-4000:]
        return done.stdout

    def sql(self, query: str) -> str:
        psql = ("docker", "compose", "exec", "-T", "db", "psql", "-U", "postgres", "-d", "bok")
        return self.do(*psql, "-qAt", "-c", query).decode().strip()

    def remove(self) -> None:
        self.run("docker", "compose", "--profile", "verktyg", "down", "-v", "--timeout", "1")
        self.run("docker", "image", "rm", f"{self.project}-app:nu", f"{self.project}-app:ny")


@dataclass
class Live(Server):
    """The application on the server, reached over the network."""

    trust: ssl.SSLContext = field(default_factory=ssl.create_default_context)

    def http(self, token: str | None) -> httpx2.AsyncClient:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return httpx2.AsyncClient(verify=self.trust, trust_env=False, headers=headers)


@dataclass
class World:
    """Everything outside the server."""

    login: Login
    monitor: Monitor
    storage: Any
    key: Any
    settings: dict[str, str]


@pytest.fixture(scope="module")
def world() -> Iterator[World]:
    login, monitor, moto = Login("0.0.0.0"), Monitor(), ThreadedMotoServer("0.0.0.0", 0)
    moto.start()
    _, s3_port = moto.get_host_and_port()
    key = pyrage.x25519.Identity.generate()
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    login.base_url = f"https://localhost:{port}"
    s3 = cast(Any, boto3).resource(
        "s3",
        endpoint_url=f"http://127.0.0.1:{s3_port}",
        region_name="us-east-1",
        aws_access_key_id="lagring-id",
        aws_secret_access_key="lagring-hemlig",
    )
    storage = s3.create_bucket(Bucket=BUCKET)
    settings = {
        "ADRESS": f"localhost:{port}",
        "AUTH_ISSUER": login.issuer,
        "AUTH_JWKS_URL": f"http://{HOST}:{login.server.server_port}/keys",
        "DB_ADMIN_PASSWORD": "admin-hemlig",
        "DB_OWNER_PASSWORD": "owner-hemlig",
        "DB_APP_PASSWORD": "app-hemlig",
        "S3_ENDPOINT": f"http://{HOST}:{s3_port}",
        "S3_REGION": "dc-test1",
        "S3_BUCKET": BUCKET,
        "S3_ACCESS_KEY": "lagring-id",
        "S3_SECRET_KEY": "lagring-hemlig",
        "KOPIA_PUBLIK_NYCKEL": str(key.to_public()),
        "SIGNAL_APP": monitor.url("/app"),
        "SIGNAL_KOPIA": monitor.url("/kopia"),
    }
    yield World(login, monitor, storage, key, settings)
    moto.stop()
    monitor.server.shutdown()
    login.server.shutdown()


@pytest.fixture(scope="module")
def machine(world: World, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Machine]:
    """A server that has been started from nothing."""
    machine = Machine(tmp_path_factory.mktemp("server"), world.settings)
    try:
        machine.do("./uppdatera")
        yield machine
    finally:
        machine.remove()


@pytest.fixture(scope="module")
def certificate(machine: Machine) -> str:
    """Caddy's own authority, which it uses for localhost."""
    root = "/data/caddy/pki/authorities/local/root.crt"
    return machine.do("docker", "compose", "exec", "-T", "webb", "cat", root).decode()


@pytest.fixture(scope="module")
def live(world: World, certificate: str) -> Iterator[Live]:
    trust = ssl.create_default_context(cadata=certificate)
    with start_blocking_portal() as portal:
        nothing = cast(Any, None)
        yield Live(nothing, world.login, nothing, portal, trust)


@pytest.fixture
def empty(world: World, tmp_path: Path, machine: Machine) -> Iterator[Machine]:
    """Another server, where nothing has been started. It borrows the image."""
    other = Machine(tmp_path, world.settings)
    machine.do("docker", "tag", f"{machine.project}-app:nu", f"{other.project}-app:nu")
    try:
        yield other
    finally:
        other.remove()


@dataclass
class Ctx:
    machine: Machine
    world: World
    live: Live
    tenant: UUID = field(default_factory=uuid4)
    address: str = ""
    result: Any = None
    running: bytes = b""
    restored: Machine | None = None

    def add_company(self) -> None:
        lines = self.machine.do("./admin", "bolag", "Åkeriet & Co").decode().splitlines()
        self.tenant = UUID(lines[0].removeprefix("Id: "))
        self.address = lines[1].removeprefix("Adress i Claude: ")

    def add_member(self) -> None:
        member = ("--tenant", str(self.tenant), "--subject", EMIL, "--role", "ansvarig")
        self.machine.do("./admin", "roll", "add", *member)

    @cached_property
    def claude(self) -> Claude:
        return Claude(self.live, self.tenant)

    def add_case(self) -> None:
        self.add_company()
        self.add_member()
        text_id = self.claude.change("lagg_in_text", text="Hotellet")["text_id"]
        draft = {"titel": "Hotellet", "kallstycken": [{"fran": "Hotellet"}]}
        self.claude.change("dela_upp", text_id=text_id, arenden=[draft])
        self.claude.change("uppdatera_arende", nummer=1, anteckning=NOTE)

    def break_connections(self) -> None:
        """What a restart of the database does to the application."""
        self.machine.sql(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'app_login'"
        )

    def copies(self) -> list[str]:
        return [copy.key for copy in self.world.storage.objects.all()]

    def latest(self) -> bytes:
        return self.machine.do("./hamta", max(self.copies()))

    def decrypted(self) -> bytes:
        """What Emil does on his own computer."""
        return pyrage.decrypt(self.latest(), [self.world.key])


@pytest.fixture
def ctx(machine: Machine, world: World, live: Live) -> Ctx:
    world.storage.objects.all().delete()
    world.monitor.signals.clear()
    return Ctx(machine, world, live)


# --- Scenarios ---


@given("att alla containrar är igång")
@given("att en version av appen är igång")
def _(ctx: Ctx) -> None:
    states = ctx.machine.do("docker", "compose", "ps", "--format", "{{.Service}} {{.State}}")
    assert sorted(states.decode().splitlines()) == ["app running", "db running", "webb running"]


@given("ett bolag som har lagts till med kommandot")
def _(ctx: Ctx) -> None:
    ctx.add_company()


@given(parsers.parse('en användare som har fått rollen "ansvarig" med kommandot'))
def _(ctx: Ctx) -> None:
    ctx.add_member()


@given("ett ärende med en anteckning")
@given("en databas med ett ärende")
def _(ctx: Ctx) -> None:
    ctx.add_case()


@given("en krypterad kopia av databasen")
@when("en krypterad kopia av databasen sparas i lagringen")
def _(ctx: Ctx) -> None:
    ctx.machine.do("./kopiera")


@given("en kopia som är 40 dagar gammal")
def _(ctx: Ctx) -> None:
    ctx.world.storage.put_object(Key=name_of_copy(40), Body=b"gammal")


@when("portarna som nås utifrån listas")
def _(ctx: Ctx) -> None:
    listed = ctx.machine.do("docker", "compose", "ps", "--format", "json").decode()
    ctx.result = {
        container["Service"]
        for container in map(json.loads, listed.splitlines())
        if any(port["PublishedPort"] for port in container["Publishers"])
    }


@when("appens databasanvändare granskas")
def _(ctx: Ctx) -> None:
    ctx.result = ctx.machine.sql(
        "SELECT string_agg(r.rolname, ',') FROM pg_auth_members AS m"
        " JOIN pg_roles AS r ON r.oid = m.roleid WHERE m.member = 'app_login'::regrole"
    )


@when("Claude ansluter till adressen som skrevs ut")
def _(ctx: Ctx) -> None:
    assert ctx.address == f"{ctx.world.login.base_url}/bolag/{ctx.tenant}/mcp"
    ctx.result = ctx.claude.use("vilket_bolag")


@when("kopian återställs till en tom databas")
def _(ctx: Ctx, empty: Machine) -> None:
    ctx.result = empty.do("./aterstall", stdin=ctx.decrypted()).decode()
    ctx.restored = empty


@when("en kopia återställs till den")
def _(ctx: Ctx) -> None:
    ctx.machine.do("./kopiera")
    ctx.result = ctx.machine.run("./aterstall", stdin=ctx.decrypted())


@when("kopieringen misslyckas")
def _(ctx: Ctx) -> None:
    ctx.result = ctx.machine.run("./kopiera", KOPIA_PUBLIK_NYCKEL="trasig")


@when("en ny version har en migrering som misslyckas")
def _(ctx: Ctx) -> None:
    folder = ctx.machine.folder / "migrations/versions"
    heads = {path.name[:4] for path in folder.glob("[0-9]*.py")}
    bad = folder / "9999_trasig.py"
    bad.write_text(
        f'revision = "9999"\ndown_revision = "{max(heads)}"\n\n\n'
        "def upgrade() -> None:\n"
        '    from alembic import op\n\n    op.execute("CREATE TABLE halv (id int)")\n'
        '    op.execute("SELECT 1/0")\n'
    )
    ctx.running = ctx.machine.do("docker", "compose", "ps", "-q", "app")
    try:
        ctx.result = ctx.machine.run("./uppdatera")
    finally:
        bad.unlink()


@when("ett anrop misslyckas")
def _(ctx: Ctx) -> None:
    with pytest.raises(ToolFailed, match="NOT_A_MEMBER"):
        ctx.claude.use("vilket_bolag")
    ctx.break_connections()
    with pytest.raises(ToolFailed, match="UNEXPECTED"):
        ctx.claude.use("vilket_bolag")


@then("är det bara webbserverns")
def _(ctx: Ctx) -> None:
    assert ctx.result == {"webb"}


@then('har den bara rollen "app"')
def _(ctx: Ctx) -> None:
    assert ctx.result == "app"


@then("är varken den eller databasens ägare superuser")
def _(ctx: Ctx) -> None:
    powerful = "SELECT rolname FROM pg_roles WHERE rolsuper OR rolbypassrls"
    assert ctx.machine.sql(powerful) == "postgres"
    assert ctx.machine.sql(
        "SELECT DISTINCT tableowner FROM pg_tables WHERE tablename = 'cases'"
    ) == ("owner")


@then('visar verktyget "vilket_bolag" bolagets namn')
def _(ctx: Ctx) -> None:
    assert ctx.result == {"bolag": "Åkeriet & Co", "roll": "ansvarig"}


@then("finns ärendet kvar med anteckningen")
def _(ctx: Ctx) -> None:
    assert ctx.restored is not None
    notes = f"SELECT note FROM case_events WHERE tenant_id = '{ctx.tenant}' AND note IS NOT NULL"
    assert ctx.restored.sql(notes) == NOTE
    assert "public.cases: " in ctx.result and "Migreringsversion: 0" in ctx.result


@then("kan appen läsa det men inget annat bolags")
def _(ctx: Ctx) -> None:
    assert ctx.restored is not None

    def seen(tenant: UUID) -> str:
        assert ctx.restored is not None
        return ctx.restored.sql(
            f"SET ROLE app_login; SET app.tenant_id = '{tenant}';"
            " SELECT DISTINCT tenant_id FROM cases"
        )

    assert seen(ctx.tenant) == str(ctx.tenant)
    assert seen(uuid4()) == ""


@then("innehåller filen inte anteckningen")
def _(ctx: Ctx) -> None:
    [name] = ctx.copies()
    stored = ctx.world.storage.Object(name).get()["Body"].read()
    assert stored.startswith(b"age-encryption.org/")
    assert ctx.latest() == stored
    with pytest.raises(pyrage.DecryptError):
        pyrage.decrypt(stored, [pyrage.x25519.Identity.generate()])
    assert ctx.decrypted().startswith(b"PGDMP")


@then("avbryts återställningen")
def _(ctx: Ctx) -> None:
    assert ctx.result.returncode != 0
    assert "inte tom" in ctx.result.stderr.decode()


@then("är ärendet oförändrat")
def _(ctx: Ctx) -> None:
    assert ctx.claude.use("visa_arende", nummer=1)["historik"][-1]["anteckning"] == NOTE


@then("finns den gamla kopian kvar")
def _(ctx: Ctx) -> None:
    assert ctx.result.returncode != 0
    assert ctx.copies() == [name_of_copy(40)]


@then("skickas ingen signal till övervakningen")
def _(ctx: Ctx) -> None:
    assert ctx.world.monitor.signals == []


@then("svarar den gamla versionen fortfarande")
def _(ctx: Ctx) -> None:
    assert ctx.result.returncode != 0
    assert ctx.machine.sql("SELECT to_regclass('halv') IS NULL") == "t"
    assert ctx.machine.do("docker", "compose", "ps", "-q", "app") == ctx.running
    ctx.add_company()
    ctx.add_member()
    assert ctx.claude.use("vilket_bolag")["roll"] == "ansvarig"


@then("innehåller loggen varken lösenord eller token")
def _(ctx: Ctx) -> None:
    done = ctx.machine.run("docker", "compose", "logs", "--no-color")
    log = (done.stdout + done.stderr).decode()
    assert str(ctx.tenant) in log and "Traceback" in log
    assert "hemlig" not in log
    # How every token begins.
    assert ctx.world.login.token(ctx.tenant, EMIL).startswith("eyJ")
    assert "eyJ" not in log and "Bearer" not in log


# --- Rules from the spec without a scenario ---


def name_of_copy(days: int) -> str:
    today = datetime.now(UTC).replace(hour=2, minute=0, second=0)
    return f"bok-{today - timedelta(days=days):%Y%m%dT%H%M%SZ}.dump.age"


def test_a_new_copy_replaces_only_those_older_than_30_days(ctx: Ctx) -> None:
    for days in (40, 31, 29):
        ctx.world.storage.put_object(Key=name_of_copy(days), Body=b"gammal")
    ctx.machine.do("./kopiera")
    kept, new = sorted(ctx.copies())
    assert kept == name_of_copy(29) and new > kept
    assert ctx.world.monitor.signals == ["/kopia"]
    assert new in ctx.machine.do("./hamta").decode()


class FailingBucket:
    """The real storage, where saving goes wrong."""

    def __init__(self, bucket: Any, stored: bytes | None) -> None:
        self.bucket, self.stored = bucket, stored

    def __getattr__(self, name: str) -> Any:
        return getattr(self.bucket, name)

    def put_object(self, Key: str, Body: bytes) -> None:
        if self.stored is None:
            raise ConnectionError
        self.bucket.put_object(Key=Key, Body=self.stored)


@pytest.mark.parametrize("stored", [None, b"halv"])
def test_old_copies_stay_when_the_storage_fails(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, stored: bytes | None
) -> None:
    monkeypatch.setenv("KOPIA_PUBLIK_NYCKEL", ctx.world.settings["KOPIA_PUBLIK_NYCKEL"])
    save = runpy.run_path(str(ROOT / "drift/kopia.py"))["save"]
    ctx.world.storage.put_object(Key=name_of_copy(40), Body=b"gammal")
    with pytest.raises((ConnectionError, SystemExit)):
        save(FailingBucket(ctx.world.storage, stored), b"en dump")
    assert name_of_copy(40) in ctx.copies()


def test_a_dump_that_fails_is_never_saved(ctx: Ctx, empty: Machine) -> None:
    """Nothing is running there, so there is nothing to copy."""
    assert empty.run("./kopiera").returncode != 0
    assert ctx.copies() == [] and ctx.world.monitor.signals == []


def test_a_copy_can_be_fetched_before_anything_is_built(ctx: Ctx, empty: Machine) -> None:
    ctx.machine.do("./kopiera")
    empty.do("docker", "image", "rm", f"{empty.project}-app:nu")
    assert empty.do("./hamta", *ctx.copies()) == ctx.latest()


def test_the_check_signals_only_when_everything_works(
    ctx: Ctx, certificate: str, tmp_path: Path
) -> None:
    authority = tmp_path / "ca.crt"
    authority.write_text(certificate)
    trust: dict[str, Any] = {"CURL_CA_BUNDLE": str(authority)}
    ctx.machine.do("./kontrollera", **trust)
    assert ctx.world.monitor.signals == ["/app"]
    for service in ("app", "db"):
        ctx.machine.do("docker", "compose", "stop", "--timeout", "1", service)
        try:
            assert ctx.machine.run("./kontrollera", **trust).returncode != 0
        finally:
            ctx.machine.do("docker", "compose", "up", "-d", "--wait", "--no-build")
    assert ctx.world.monitor.signals == ["/app"]
    ctx.add_company()
    ctx.add_member()
    with suppress(ToolFailed):  # The first call may meet a connection that is gone.
        ctx.claude.use("vilket_bolag")
    assert ctx.claude.use("vilket_bolag")["roll"] == "ansvarig"


def test_updating_again_keeps_everything(ctx: Ctx) -> None:
    ctx.add_case()
    ctx.machine.do("./uppdatera")
    assert ctx.claude.use("visa_arende", nummer=1)["titel"] == "Hotellet"


# --- The login of the fetch from Fortnox ---

WHO = """
import os
from sqlalchemy import create_engine, text
with create_engine(os.environ["DATABASE_SYNC_URL"]).connect() as conn:
    print(conn.execute(text("SELECT current_user || ' ' || rolsuper::text || ' '"
        " || rolbypassrls::text FROM pg_roles WHERE rolname = current_user")).scalar())
"""


def sync_password(machine: Machine) -> str:
    lines = (machine.folder / "drift/.env").read_text().splitlines()
    [password] = [line.partition("=")[2] for line in lines if line.startswith("DB_SYNC_PASSWORD=")]
    assert len(password) == 48
    return password


def logs_in_from_the_app(machine: Machine) -> str:
    return machine.do("docker", "compose", "exec", "-T", "app", "python", "-c", WHO).decode()


def test_the_fetch_has_a_login_of_its_own(machine: Machine) -> None:
    assert logs_in_from_the_app(machine).strip() == "sync_login false false"
    roles = (
        "SELECT string_agg(r.rolname, ',') FROM pg_auth_members AS m"
        " JOIN pg_roles AS r ON r.oid = m.roleid WHERE m.member = 'sync_login'::regrole"
    )
    assert machine.sql(roles) == "sync"


def test_an_update_gives_a_running_server_the_login(machine: Machine) -> None:
    """The server was started before there was one, so its settings lack the password."""
    before = sync_password(machine)
    settings = machine.folder / "drift/.env"
    kept = [line for line in settings.read_text().splitlines() if "DB_SYNC_PASSWORD" not in line]
    settings.write_text("\n".join(kept))  # The last line has no end either.
    machine.sql("DROP ROLE sync_login")
    machine.do("docker", "compose", "up", "-d", "--wait", "--no-build")  # Works without it.
    told = machine.do("./uppdatera").decode()
    created = sync_password(machine)
    assert created != before
    assert ".env" in told and created not in told
    assert settings.read_text().startswith("\n".join(kept) + "\n")
    assert logs_in_from_the_app(machine).startswith("sync_login")
    machine.do("./uppdatera")
    assert sync_password(machine) == created
    done = machine.run("docker", "compose", "logs", "--no-color")
    assert created not in (done.stdout + done.stderr).decode()


def test_the_password_of_the_settings_is_the_one_that_works(machine: Machine) -> None:
    machine.sql("ALTER ROLE sync_login PASSWORD 'annat'")
    machine.do("./uppdatera")
    assert logs_in_from_the_app(machine).startswith("sync_login")


def test_a_broken_copy_restores_nothing(ctx: Ctx, empty: Machine) -> None:
    ctx.add_case()
    ctx.machine.do("./kopiera")
    dump = ctx.decrypted()
    assert empty.run("./aterstall", stdin=dump[: len(dump) // 2]).returncode != 0
    assert empty.sql("SELECT to_regclass('cases') IS NULL") == "t"
    empty.do("./aterstall", stdin=dump)


def test_an_address_that_is_missing_stops_the_start(machine: Machine) -> None:
    assert machine.run("docker", "compose", "config", "-q", ADRESS="").returncode != 0


def test_no_supplier_is_named_outside_the_instructions() -> None:
    for path in (ROOT / "drift").iterdir():
        if path.is_file() and path.name not in ("README.md", ".env"):
            assert not [
                n
                for n in ("upcloud", "glesys", "auth0", "healthchecks")
                if n in path.read_text().lower()
            ], path


@pytest.mark.parametrize("arguments", [["bolag", " "], ["bolag"], ["annat"], []])
def test_a_command_that_makes_no_sense_adds_nothing(machine: Machine, arguments: list[str]) -> None:
    before = machine.sql("SELECT count(*) FROM tenants")
    assert machine.run("./admin", *arguments).returncode != 0
    assert machine.sql("SELECT count(*) FROM tenants") == before
