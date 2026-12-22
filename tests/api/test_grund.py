"""Acceptance and property tests for the API foundation, bound to specs/api/grund.feature."""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Annotated, Any
from uuid import UUID, uuid4

import jwt
import pytest
import schemathesis
from conftest import Database
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from fastapi import APIRouter, Depends
from fastapi.testclient import TestClient
from httpx2 import Response
from hypothesis import HealthCheck, settings
from hypothesis import given as for_all
from hypothesis import strategies as st
from jwt.algorithms import ECAlgorithm, RSAAlgorithm
from pydantic import BaseModel, Field
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import Connection, text

from my_accountant.api import members
from my_accountant.api.access import Member, Role, current_member, tenant_connection, tenant_router
from my_accountant.api.app import UnsafeDatabase, create, create_app
from my_accountant.api.config import MissingSettings, Settings
from my_accountant.db.outbox import NotBookable
from my_accountant.ledger.periods import PeriodError, PeriodErrorCode
from my_accountant.memory.cases import CaseBank, CaseDraft, Span

scenarios("api/grund.feature")

BASE = "https://bok.example"
ISSUER = "https://login.example/"
EMIL = "login|emil"
AUDITOR = "login|revisorn"
LABELS = {"ansvarig": Role.MANAGER, "läsare": Role.READER}


class LoginService:
    """Signs tokens and publishes its keys, as the external service does."""

    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(RSAAlgorithm.to_jwk(self.key.public_key()))
        self.curve = ec.generate_private_key(ec.SECP256R1())
        curve = json.loads(ECAlgorithm.to_jwk(self.curve.public_key()))
        keys = [{**jwk, "kid": "k", "use": "sig"}, {**curve, "kid": "curve", "use": "sig"}]
        self.answer = json.dumps({"keys": keys}).encode()
        self.asked = 0
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                service.asked += 1
                self.send_response(200)
                self.end_headers()
                self.wfile.write(service.answer)

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/keys"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def token(self, tenant: UUID, subject: str = EMIL, **changes: object) -> str:
        claims: dict[str, object] = {
            "iss": ISSUER,
            "sub": subject,
            "aud": [f"{BASE}/bolag/{tenant}/mcp", f"{ISSUER}userinfo"],
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            **changes,
        }
        claims = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(claims, self.key, "RS256", {"kid": "k"})


class Note(BaseModel):
    text: str = Field(pattern=r"\S")


@dataclass
class Gate:
    """Lets a test hold or break a request after it has written something."""

    broken: bool = False
    refuse: bool = False
    slow: bool = False


InTransaction = Annotated[Connection, Depends(tenant_connection)]


def probe_router(gate: Gate) -> Any:
    """Endpoints as another node would write them."""
    router = tenant_router("/api/prov")

    @router.post("", status_code=201)
    def _(
        note: Note, conn: InTransaction, member: Annotated[Member, Depends(current_member)]
    ) -> Any:
        intake = CaseBank(conn).add_intake(note.text, member.subject)
        if gate.slow:
            threading.Event().wait(0.2)
        if gate.broken:
            raise RuntimeError("hemlig detalj")
        if gate.refuse:
            raise LookupError("ärende 7 finns inte")
        return {"id": str(intake.id)}

    @router.post("/dela")
    def _(conn: InTransaction) -> None:
        bank = CaseBank(conn)
        bank.split(bank.add_intake("Hej", "Emil"), [CaseDraft(" ", (Span(0, 3),))] * 2, "Emil")

    @router.post("/last")
    def _(conn: InTransaction) -> None:
        raise NotBookable(PeriodError(PeriodErrorCode.PERIOD_LOCKED, "perioden är låst", None))

    @router.get("/skriver")
    def _(conn: InTransaction) -> None:
        CaseBank(conn).add_intake("Hej", "Emil")

    @router.get("/delat-med-noll")
    def _(conn: InTransaction) -> None:
        conn.execute(text("SELECT 1 / 0"))

    @router.get("/bugg")
    def _() -> None:
        dict[str, str]()["hemlig detalj"]

    @router.delete("/namn/{name}")
    def _(name: str) -> str:
        return name

    for method in ("PUT", "PATCH", "DELETE"):
        router.add_api_route("/annat", lambda: {}, methods=[method])

    return router


@pytest.fixture(scope="session")
def login() -> Iterator[LoginService]:
    service = LoginService()
    yield service
    service.server.shutdown()


@dataclass
class Ctx:
    db: Database
    login: LoginService
    client: TestClient
    gate: Gate
    a: UUID
    b: UUID
    responses: list[Response] = field(default_factory=lambda: [])
    token: str = ""

    @property
    def response(self) -> Response:
        return self.responses[-1]

    def get(self, tenant: UUID, path: str = "mig", token: str | None = None) -> Response:
        token = token or self.login.token(tenant)
        headers = {"Authorization": f"Bearer {token}"}
        self.responses.append(self.client.get(f"/bolag/{tenant}/api/{path}", headers=headers))
        return self.response

    def write(
        self,
        key: str | None,
        content: str = "Hej",
        subject: str = EMIL,
        tenant: UUID | None = None,
        path: str = "prov",
        method: str = "POST",
    ) -> Response:
        tenant = tenant or self.a
        headers = {"Authorization": f"Bearer {self.login.token(tenant, subject)}"}
        if key is not None:
            headers["Idempotency-Key"] = key
        response = self.client.request(
            method, f"/bolag/{tenant}/api/{path}", headers=headers, json={"text": content}
        )
        self.responses.append(response)
        return response

    def saved(self, tenant: UUID | None = None) -> int:
        with self.db.owner.connect() as conn:
            return conn.execute(
                text("SELECT count(*) FROM case_intakes WHERE tenant_id = :id"),
                {"id": tenant or self.a},
            ).scalar_one()

    def role(self, tenant: UUID, subject: str, role: Role | None) -> None:
        with self.db.owner.begin() as conn:
            if role is None:
                members.remove(conn, tenant, ISSUER, subject)
            else:
                members.add(conn, tenant, ISSUER, subject, role)


@pytest.fixture(scope="session")
def api(db: Database, login: LoginService) -> Iterator[tuple[TestClient, Gate]]:
    gate = Gate()
    config = Settings(ISSUER, login.url, BASE, "postgresql+psycopg://unused")
    app = create_app(config, db.app, [probe_router(gate)])
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, gate


@pytest.fixture
def ctx(db: Database, login: LoginService, api: tuple[TestClient, Gate]) -> Iterator[Ctx]:
    client, gate = api
    ctx = Ctx(db, login, client, gate, db.new_tenant(), db.new_tenant())
    ctx.role(ctx.a, EMIL, Role.MANAGER)
    yield ctx
    gate.broken = gate.refuse = gate.slow = False


# --- Scenarios ---


@given("att Emil är ansvarig i bolag A")
@given("att det finns ett bolag B där Emil inte har någon roll")
def _(ctx: Ctx) -> None:
    assert ctx.a != ctx.b


@given("att Revisorn är läsare i bolag A")
def _(ctx: Ctx) -> None:
    ctx.role(ctx.a, AUDITOR, Role.READER)


@given("att Emils roll i bolag A tas bort")
def _(ctx: Ctx) -> None:
    assert ctx.get(ctx.a).status_code == 200
    ctx.role(ctx.a, EMIL, None)


@given('att Emil har skickat ett skrivande anrop med nyckeln "k-1"')
def _(ctx: Ctx) -> None:
    assert ctx.write("k-1").status_code == 201


@given("ett skrivande anrop som misslyckas efter att ha sparat halva ändringen")
def _(ctx: Ctx) -> None:
    ctx.gate.broken = True
    assert ctx.write("k-1").status_code == 500


@given("att inloggningstjänstens adress saknas i konfigurationen", target_fixture="environment")
def _() -> dict[str, str]:
    return {"API_BASE_URL": BASE, "DATABASE_URL": "postgresql+psycopg://x", "AUTH_JWKS_URL": " "}


@when("API:t startas", target_fixture="refusal")
def _(environment: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.delenv("AUTH_ISSUER", raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(MissingSettings) as caught:
        create()
    return str(caught.value)


@when("Emil frågar bolag A vem han är")
def _(ctx: Ctx) -> None:
    ctx.get(ctx.a)


@when("någon anropar bolag A utan token")
def _(ctx: Ctx) -> None:
    ctx.responses.append(ctx.client.get(f"/bolag/{ctx.a}/api/mig"))


BAD_TOKENS: dict[str, Callable[[Ctx], str]] = {
    "har gått ut": lambda ctx: ctx.login.token(
        ctx.a, exp=datetime.now(UTC) - timedelta(seconds=90)
    ),
    "är signerad med en annan nyckel": lambda ctx: jwt.encode(
        jwt.decode(ctx.login.token(ctx.a), options={"verify_signature": False}),
        ctx.login.stranger,
        "RS256",
        {"kid": "k"},
    ),
    "saknar signatur": lambda ctx: jwt.encode(
        jwt.decode(ctx.login.token(ctx.a), options={"verify_signature": False}),
        "",
        "none",
        {"kid": "k"},
    ),
    "kommer från en annan utfärdare": lambda ctx: ctx.login.token(ctx.a, iss="https://evil/"),
    "är utfärdad för bolag B": lambda ctx: ctx.login.token(ctx.b),
}


@when(parsers.parse("bolag A anropas med en token som {problem}"))
def _(ctx: Ctx, problem: str, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    ctx.role(ctx.b, EMIL, Role.MANAGER)
    ctx.token = BAD_TOKENS[problem](ctx)
    ctx.get(ctx.a, token=ctx.token)


@when("Emil anropar bolag B med en token för bolag B")
def _(ctx: Ctx) -> None:
    ctx.get(ctx.b)


@when("Revisorn skickar ett skrivande anrop")
def _(ctx: Ctx) -> None:
    ctx.write("k-1", subject=AUDITOR)


@when('Emil skickar samma skrivande anrop två gånger med nyckeln "k-1"')
def _(ctx: Ctx) -> None:
    ctx.write("k-1")
    ctx.write("k-1")


@when('Emil skickar samma skrivande anrop två gånger samtidigt med nyckeln "k-1"')
def _(ctx: Ctx) -> None:
    ctx.gate.slow = True
    with ThreadPoolExecutor() as pool:
        for copy in [pool.submit(ctx.write, "k-1") for _ in range(2)]:
            copy.result()


@when('Emil skickar ett annat innehåll med nyckeln "k-1"')
def _(ctx: Ctx) -> None:
    ctx.write("k-1", "Något annat")


@when("Emil skickar ett skrivande anrop utan nyckel")
def _(ctx: Ctx) -> None:
    ctx.write(None)


@when("Emil skickar det igen med samma nyckel och det lyckas")
def _(ctx: Ctx) -> None:
    ctx.gate.broken = False
    assert ctx.write("k-1").status_code == 201


@then(parsers.parse('är svaret bolagets namn och rollen "{role}"'))
def _(ctx: Ctx, role: str) -> None:
    assert ctx.response.status_code == 200
    assert ctx.response.json() == {"bolag": "Testbolaget", "roll": role}
    assert LABELS[role] == Role.MANAGER


@then(parsers.parse("blir svaret {status:d}"))
def _(ctx: Ctx, status: int) -> None:
    assert ctx.response.status_code == status


@then(parsers.parse('blir svaret {status:d} med felet "{code}"'))
def _(ctx: Ctx, status: int, code: str) -> None:
    assert (ctx.response.status_code, ctx.response.json()["code"]) == (status, code)
    assert ctx.response.headers["content-type"] == "application/problem+json"
    assert ctx.response.json()["detail"]


@then("svaret pekar på metadata som anger inloggningstjänsten")
def _(ctx: Ctx) -> None:
    where = f"{BASE}/.well-known/oauth-protected-resource/bolag/{ctx.a}/mcp"
    assert ctx.response.headers["www-authenticate"] == f'Bearer resource_metadata="{where}"'
    metadata = ctx.client.get(where.removeprefix(BASE))
    assert metadata.status_code == 200
    assert metadata.json()["resource"] == f"{BASE}/bolag/{ctx.a}/mcp"
    assert metadata.json()["authorization_servers"] == [ISSUER]


@then("tokenen finns varken i svaret eller i loggen")
def _(ctx: Ctx, caplog: pytest.LogCaptureFixture) -> None:
    seen = ctx.response.text + str(ctx.response.headers) + caplog.text
    assert not [part for part in ctx.token.split(".")[1:] if part and part in seen]


@then("svaret är likadant för ett bolag som inte finns")
def _(ctx: Ctx) -> None:
    known = ctx.response
    unknown = ctx.get(uuid4())
    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())
    assert EMIL in unknown.json()["detail"]


@then("inget är sparat")
@then("är inget sparat")
def _(ctx: Ctx) -> None:
    assert ctx.saved() == 0


@then("är det utfört en gång")
@then("det är utfört en gång")
def _(ctx: Ctx) -> None:
    assert ctx.saved() == 1


@then("båda svaren är lika")
def _(ctx: Ctx) -> None:
    first, second = ctx.responses[-2:]
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert first.headers["content-type"] == second.headers["content-type"]


@then("avbryts starten med ett fel som säger vad som saknas")
def _(refusal: str) -> None:
    assert "AUTH_ISSUER" in refusal
    assert "AUTH_JWKS_URL" in refusal
    assert "API_BASE_URL" not in refusal


# --- Invariants ---


@settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@for_all(st.lists(st.sampled_from(["a", "b", "c"]), min_size=1, max_size=12))
def test_each_key_is_carried_out_once_however_often_it_is_sent(
    db: Database, login: LoginService, api: tuple[TestClient, Gate], keys: Sequence[str]
) -> None:
    ctx = Ctx(db, login, *api, db.new_tenant(), db.new_tenant())
    ctx.role(ctx.a, EMIL, Role.MANAGER)
    with ThreadPoolExecutor(12) as pool:
        copies = [(key, pool.submit(ctx.write, key, key)) for key in keys]
    answers = {(key, copy.result().text) for key, copy in copies}
    assert ctx.saved() == len(set(keys)) == len(answers)
    assert {r.status_code for r in ctx.responses} == {201}


def test_many_copies_of_a_request_do_not_block_the_api(ctx: Ctx) -> None:
    """More copies than there are database connections and threads."""
    ctx.gate.slow = True
    with ThreadPoolExecutor(60) as pool:
        answers = [copy.result() for copy in [pool.submit(ctx.write, "k-1") for _ in range(60)]]
    assert {answer.status_code for answer in answers} == {201}
    assert ctx.saved() == 1


_ANY_HEALTH: Any = list(HealthCheck)


def test_no_request_ends_in_a_server_error(ctx: Ctx) -> None:
    app: Any = ctx.client.app
    schema: Any = schemathesis.openapi.from_dict(app.openapi())
    token = ctx.login.token(ctx.a)
    tried: set[str] = set()

    for result in schema.get_all_operations():
        operation = result.ok()
        if operation.path.endswith(("/bugg", "/skriver", "/delat-med-noll")):
            continue

        @settings(max_examples=25, deadline=None, suppress_health_check=_ANY_HEALTH)
        @for_all(case=operation.as_strategy())
        def attempt(case: Any) -> None:
            if "tenant_id" in case.path_parameters:
                case.path_parameters["tenant_id"] = str(ctx.a)
            headers = {"Authorization": f"Bearer {token}"}
            sent = case.as_transport_kwargs("", headers=headers)
            sent.pop("cookies", None)
            answer = ctx.client.request(**sent)
            assert answer.status_code < 500

        attempt()
        tried.add(f"{operation.method.upper()} {operation.path}")
    assert "POST /bolag/{tenant_id}/api/prov" in tried
    assert "GET /halsa" in tried


# --- Rules from the spec without a scenario ---


def test_health_needs_no_login(ctx: Ctx) -> None:
    response = ctx.client.get("/halsa")
    assert (response.status_code, response.json()) == (200, {"status": "ok"})


def test_metadata_does_not_tell_which_companies_exist(ctx: Ctx) -> None:
    def metadata(tenant: UUID) -> str:
        path = f"/.well-known/oauth-protected-resource/bolag/{tenant}/mcp"
        return ctx.client.get(path).text.replace(str(tenant), "")

    assert metadata(ctx.a) == metadata(uuid4())


@pytest.mark.parametrize("claim", ["exp", "iss", "aud", "sub"])
def test_a_token_without_a_required_claim_is_refused(ctx: Ctx, claim: str) -> None:
    changes: dict[str, Any] = {claim: None}
    assert ctx.get(ctx.a, token=ctx.login.token(ctx.a, **changes)).status_code == 401


@pytest.mark.parametrize("token", ["", "x", "a.b.c", "å.ä.ö", "Bearer"])
def test_garbage_is_not_a_token(ctx: Ctx, token: str) -> None:
    headers = {b"Authorization": f"Bearer {token}".encode()}
    response = ctx.client.get(f"/bolag/{ctx.a}/api/mig", headers=headers)
    assert response.status_code == 401


def test_a_symmetric_token_signed_with_the_public_key_is_refused(ctx: Ctx) -> None:
    claims = jwt.decode(ctx.login.token(ctx.a), options={"verify_signature": False})
    token = jwt.encode(claims, "k" * 64, "HS256", {"kid": "k"})
    assert ctx.get(ctx.a, token=token).status_code == 401


def test_a_small_clock_difference_is_accepted(ctx: Ctx) -> None:
    token = ctx.login.token(ctx.a, exp=datetime.now(UTC) - timedelta(seconds=30))
    assert ctx.get(ctx.a, token=token).status_code == 200


def test_a_silent_login_service_is_not_the_users_fault(ctx: Ctx) -> None:
    config = Settings(ISSUER, "http://127.0.0.1:1/keys", BASE, "postgresql+psycopg://unused")
    with TestClient(create_app(config, ctx.db.app)) as client:
        other = replace(ctx, client=client)
        assert other.get(ctx.a).status_code == 503


def test_a_valid_token_works_while_the_login_service_is_down(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1000.0
    monkeypatch.setattr("my_accountant.api.tokens.monotonic", lambda: now)
    service = LoginService()
    service.key = ctx.login.key
    service.answer = ctx.login.answer
    config = Settings(ISSUER, service.url, BASE, "postgresql+psycopg://unused")
    with TestClient(create_app(config, ctx.db.app)) as client:
        other = replace(ctx, client=client, login=service)
        assert other.get(ctx.a).status_code == 200
        service.answer = b"<html>Vi underh\xc3\xa5ller tj\xc3\xa4nsten</html>"
        now += 3600
        assert other.get(ctx.a).status_code == 200
        unknown = jwt.encode({"sub": "x"}, service.key, "RS256", {"kid": "okänd"})
        assert other.get(ctx.a, token=unknown).status_code == 503
        asked = service.asked
        for _ in range(5):
            other.get(ctx.a, token=unknown)
        assert service.asked == asked
        now += 24 * 3600
        assert other.get(ctx.a).status_code == 503
    service.server.shutdown()


def test_a_replaced_key_is_fetched(ctx: Ctx, monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1000.0
    monkeypatch.setattr("my_accountant.api.tokens.monotonic", lambda: now)
    service = LoginService()
    first = service.answer
    config = Settings(ISSUER, service.url, BASE, "postgresql+psycopg://unused")
    service.answer = b'{"keys": [%s]}' % json.dumps(json.loads(first)["keys"][1]).encode()
    with TestClient(create_app(config, ctx.db.app)) as client:
        other = replace(ctx, client=client, login=service)
        assert other.get(ctx.a).status_code == 401
        service.answer = first
        now += 60
        assert other.get(ctx.a).status_code == 200
    service.server.shutdown()


def test_a_token_signed_with_a_curve_is_accepted(ctx: Ctx) -> None:
    claims = jwt.decode(ctx.login.token(ctx.a), options={"verify_signature": False})
    token = jwt.encode(claims, ctx.login.curve, "ES256", {"kid": "curve"})
    assert ctx.get(ctx.a, token=token).status_code == 200


def test_the_api_does_not_start_as_the_owner_of_the_database(ctx: Ctx) -> None:
    app = create_app(_config(ctx), ctx.db.owner)
    with pytest.raises(UnsafeDatabase), TestClient(app):
        pass


def test_a_role_in_one_company_is_none_in_another_even_without_row_level_security(
    ctx: Ctx,
) -> None:
    """The owner sees every row. Without its start, the application does not refuse it."""
    other = replace(ctx, client=TestClient(create_app(_config(ctx), ctx.db.owner)))
    assert other.get(ctx.a).status_code == 200
    assert other.get(ctx.b).status_code == 403


def _config(ctx: Ctx) -> Settings:
    return Settings(ISSUER, ctx.login.url, BASE, "postgresql+psycopg://unused")


def test_a_reading_request_cannot_change_anything(ctx: Ctx) -> None:
    assert ctx.get(ctx.a, "prov/skriver").status_code == 500
    assert ctx.saved() == 0


def test_an_unguarded_route_is_not_let_in(ctx: Ctx) -> None:
    plain = APIRouter()
    plain.add_api_route("/oskyddad", lambda: {})
    nested = tenant_router("/api")
    nested.include_router(plain)
    for router in (plain, nested):
        with pytest.raises(ValueError, match="saknar kontroll av inloggning"):
            create_app(_config(ctx), ctx.db.app, [router])


def test_the_api_description_is_not_public(ctx: Ctx) -> None:
    assert ctx.client.get("/openapi.json").status_code == 404


def test_a_role_belongs_to_the_login_service_that_issued_the_token(ctx: Ctx) -> None:
    with ctx.db.owner.begin() as conn:
        members.add(conn, ctx.b, "https://annan.example/", EMIL, Role.MANAGER)
    assert ctx.get(ctx.b).status_code == 403


def test_a_reader_can_read(ctx: Ctx) -> None:
    ctx.role(ctx.a, AUDITOR, Role.READER)
    response = ctx.get(ctx.a, token=ctx.login.token(ctx.a, AUDITOR))
    assert response.json()["roll"] == "läsare"


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
def test_every_writing_method_needs_a_role_and_a_key(ctx: Ctx, method: str) -> None:
    ctx.role(ctx.a, AUDITOR, Role.READER)
    refused = ctx.write("k", subject=AUDITOR, path="prov/annat", method=method)
    assert refused.json()["code"] == "READ_ONLY"
    missing = ctx.write(None, path="prov/annat", method=method)
    assert missing.json()["code"] == "IDEMPOTENCY_KEY_MISSING"
    assert ctx.write("k", path="prov/annat", method=method).status_code == 200


def test_a_key_belongs_to_one_method_and_address(ctx: Ctx) -> None:
    assert ctx.write("k", path="prov/annat", method="PUT").status_code == 200
    for path, method in [("prov/annat", "DELETE"), ("prov", "POST"), ("prov/annat?x=1", "PUT")]:
        assert ctx.write("k", path=path, method=method).json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_addresses_that_look_alike_are_told_apart(ctx: Ctx) -> None:
    assert ctx.write("k", path="prov/namn/a%0Ab", method="DELETE").json() == "a\nb"
    response = ctx.write("k", path="prov/namn/ab", method="DELETE")
    assert response.json()["code"] == "IDEMPOTENCY_KEY_REUSED"


def test_a_key_belongs_to_one_user_and_company(ctx: Ctx) -> None:
    ctx.role(ctx.a, AUDITOR, Role.MANAGER)
    ctx.role(ctx.b, EMIL, Role.MANAGER)
    answers = [ctx.write("k"), ctx.write("k", subject=AUDITOR), ctx.write("k", tenant=ctx.b)]
    assert len({answer.json()["id"] for answer in answers}) == 3
    assert (ctx.saved(), ctx.saved(ctx.b)) == (2, 1)


def test_a_saved_answer_is_not_given_to_someone_who_lost_the_role(ctx: Ctx) -> None:
    ctx.write("k")
    ctx.role(ctx.a, EMIL, None)
    assert ctx.write("k").status_code == 403


@pytest.mark.parametrize("key", ["", " ", "x" * 256])
def test_an_unusable_key_is_refused(ctx: Ctx, key: str) -> None:
    assert ctx.write(key).status_code == 400
    assert ctx.saved() == 0


def test_an_error_answer_is_not_saved(ctx: Ctx) -> None:
    ctx.gate.refuse = True
    response = ctx.write("k")
    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")
    assert response.json()["detail"] == "ärende 7 finns inte"
    assert ctx.saved() == 0
    ctx.gate.refuse = False
    assert ctx.write("k").status_code == 201


def test_the_errors_of_the_core_are_all_reported(ctx: Ctx) -> None:
    response = ctx.write("k", path="prov/dela")
    assert response.status_code == 422
    assert [error["code"] for error in response.json()["errors"]] == ["MISSING_TITLE"] * 2
    assert response.json()["errors"][1]["message"] == "ärende 2: rubriken saknas"
    assert ctx.saved() == 0


def test_a_single_error_of_the_core_is_reported_too(ctx: Ctx) -> None:
    response = ctx.write("k", path="prov/last")
    assert response.status_code == 422
    assert response.json()["errors"] == [{"code": "PERIOD_LOCKED", "message": "perioden är låst"}]


def test_text_the_database_cannot_hold_is_the_callers_error(ctx: Ctx) -> None:
    assert ctx.write("k", "noll\x00tecken").status_code == 422


def test_an_invalid_body_is_described_without_repeating_it(ctx: Ctx) -> None:
    token = ctx.login.token(ctx.a)
    response = ctx.client.post(
        f"/bolag/{ctx.a}/api/prov",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "k"},
        json={"text": ["hemligt"]},
    )
    assert (response.status_code, response.json()["code"]) == (422, "INVALID_REQUEST")
    assert response.json()["errors"][0]["field"] == "body.text"
    assert "hemligt" not in response.text


def test_an_unexpected_error_only_shows_an_id(ctx: Ctx, caplog: pytest.LogCaptureFixture) -> None:
    ctx.gate.broken = True
    for response in (
        ctx.write("k"),
        ctx.get(ctx.a, "prov/bugg"),
        ctx.get(ctx.a, "prov/delat-med-noll"),
    ):
        assert response.status_code == 500
        assert response.headers["content-type"] == "application/problem+json"
        assert "hemlig" not in response.text
        assert response.json()["id"] in caplog.text


def test_unknown_addresses_and_methods_are_problems_too(ctx: Ctx) -> None:
    for method, path, status in [("GET", "/finns-inte", 404), ("DELETE", "/halsa", 405)]:
        response = ctx.client.request(method, path)
        assert response.status_code == status
        assert response.headers["content-type"] == "application/problem+json"


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO members (issuer, subject, role) VALUES ('i', 's', 'MANAGER')",
        "UPDATE members SET role = 'MANAGER'",
        "DELETE FROM members",
        "UPDATE idempotent_requests SET status = 200",
        "DELETE FROM idempotent_requests",
    ],
)
def test_the_app_cannot_give_itself_a_role_or_rewrite_answers(ctx: Ctx, statement: str) -> None:
    with ctx.db.app.connect() as conn, pytest.raises(Exception, match="permission denied"):
        conn.execute(text(statement))


def test_roles_are_managed_from_the_command_line(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = ctx.db.owner.url.render_as_string(hide_password=False)
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AUTH_ISSUER", f"{ISSUER} ")
    who = ["--tenant", str(ctx.b), "--subject", AUDITOR]
    token = ctx.login.token(ctx.b, AUDITOR)

    assert members.main(["add", *who, "--role", "läsare"]) == 0
    assert ctx.get(ctx.b, token=token).json()["roll"] == "läsare"
    assert members.main(["add", *who, "--role", "ansvarig"]) == 0
    assert ctx.get(ctx.b, token=token).json()["roll"] == "ansvarig"
    assert members.main(["remove", *who]) == 0
    assert ctx.get(ctx.b, token=token).status_code == 403

    assert members.main(["remove", *who]) == 1
    missing = ["--tenant", str(uuid4()), "--subject", AUDITOR]
    assert members.main(["add", *missing, "--role", "läsare"]) == 1
    assert "finns inte" in capsys.readouterr().err
