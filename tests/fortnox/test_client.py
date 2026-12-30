"""Tests for the client that can only read, and a stand-in for Fortnox.

The stand-in is an ``httpx2`` transport below everything the application adds, so it sees
exactly what would have left the application. The interface, where the spec is silent:

* ``FortnoxSettings(client_id, client_secret)`` with ``from_env`` and ``missing``.
* ``Fortnox(settings, transport=, clock=, sleep=)`` is one per application. ``clock`` gives
  seconds since 1970. ``client(tenant_id)`` takes the ``TenantId`` of Fortnox.
* ``FortnoxClient.get(path, params)`` answers with ``content`` and ``json()``. ``path`` is
  relative to the API, such as ``financialyears``.
* ``ReadOnlyTransport(inner)`` raises ``NotReadOnly`` before anything is sent.
* ``FortnoxError`` has ``code`` and ``detail``. Besides the codes in the spec there is
  ``NOT_CONFIGURED``, for keys that are missing on the server or that Fortnox refuses.
"""

from __future__ import annotations

import base64
import logging
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx2
import pytest
from hypothesis import given
from hypothesis import strategies as st

from my_accountant.fortnox import FortnoxError
from my_accountant.fortnox.client import FortnoxClient, NotReadOnly, ReadOnlyTransport
from my_accountant.fortnox.connection import Fortnox, FortnoxSettings

API = "https://api.fortnox.se/3/"
TOKENS = "https://apps.fortnox.se/oauth-v1/token"
CLIENT_ID = "app-i-portalen"
CLIENT_SECRET = "mycket-hemlig-nyckel"
SCOPES = {"bookkeeping", "settings", "connectfile", "companyinformation"}


@dataclass
class Sent:
    method: str
    url: str
    at: float


@dataclass
class FakeFortnox:
    """Fortnox as the application sees it, with a clock that only moves when told to."""

    now: float = 1_800_000_000.0
    companies: dict[int, tuple[str, str]] = field(
        default_factory=lambda: {101: ("Testbolaget i Fortnox AB", "556000-0001")}
    )
    consents: set[int] = field(default_factory=lambda: set[int]())
    codes: dict[str, tuple[int, str]] = field(default_factory=lambda: dict[str, tuple[int, str]]())
    tokens: dict[str, tuple[int, float]] = field(
        default_factory=lambda: dict[str, tuple[int, float]]()
    )
    sent: list[Sent] = field(default_factory=lambda: list[Sent]())
    answers: list[httpx2.Response] = field(default_factory=lambda: list[httpx2.Response]())
    """What the API answers first, instead of the usual."""
    secrets: list[str] = field(default_factory=lambda: [CLIENT_SECRET])
    """Everything that must never be seen outside the package."""

    def __post_init__(self) -> None:
        self._lock = threading.RLock()

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.now += seconds

    def app(self, secret: str = CLIENT_SECRET) -> Fortnox:
        return Fortnox(
            FortnoxSettings(CLIENT_ID, secret),
            transport=httpx2.MockTransport(self.answer),
            clock=self.clock,
            sleep=self.sleep,
        )

    def client(self, tenant_id: int = 101) -> FortnoxClient:
        self.consents.add(tenant_id)
        return self.app().client(tenant_id)

    def to_api(self) -> list[Sent]:
        return [sent for sent in self.sent if urlsplit(sent.url).hostname == "api.fortnox.se"]

    def approve(self, link: str, tenant_id: int = 101) -> str:
        """Log in and approve in the browser. The address that Fortnox sends it back to."""
        address, _, query = link.partition("?")
        asked = {name: value for name, [value] in parse_qs(query).items()}
        assert address == "https://apps.fortnox.se/oauth-v1/auth"
        assert asked["client_id"] == CLIENT_ID
        assert asked["response_type"] == "code"
        assert asked["account_type"] == "service"
        assert set(asked["scope"].split()) == SCOPES
        self.consents.add(tenant_id)
        code = f"engangskod-{len(self.codes)}"
        self.codes[code] = (tenant_id, asked["redirect_uri"])
        self.secrets.append(code)
        return f"{asked['redirect_uri']}?{urlencode({'code': code, 'state': asked['state']})}"

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        with self._lock:
            self.sent.append(Sent(request.method, str(request.url), self.now))
            if str(request.url) == TOKENS and request.method == "POST":
                return self._token(request)
            assert request.url.host == "api.fortnox.se", request.url
            if self.answers:
                return self.answers.pop(0)
            return self._read(request)

    def _token(self, request: httpx2.Request) -> httpx2.Response:
        basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
        if request.headers.get("Authorization") != f"Basic {basic}":
            return httpx2.Response(401, json={"error": "invalid_client"})
        form = {name: value for name, [value] in parse_qs(request.content.decode()).items()}
        if form["grant_type"] == "authorization_code":
            tenant_id, redirect_uri = self.codes.pop(form["code"], (0, ""))
            if not tenant_id or form["redirect_uri"] != redirect_uri:
                return httpx2.Response(400, json={"error": "invalid_grant"})
        else:
            assert form["grant_type"] == "client_credentials"
            tenant_id = int(request.headers["TenantId"])
        if tenant_id not in self.consents:
            return httpx2.Response(400, json={"error": "invalid_grant"})
        token = f"token-{len(self.tokens)}-hemlig"
        self.tokens[token] = (tenant_id, self.now + 3600)
        self.secrets.append(token)
        return httpx2.Response(200, json={"access_token": token, "expires_in": 3600})

    def _read(self, request: httpx2.Request) -> httpx2.Response:
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        tenant_id, expires = self.tokens.get(token, (0, 0.0))
        if tenant_id not in self.consents or expires <= self.now:
            return failed(401, 2000310, "Ogiltig inloggning")
        name, number = self.companies[tenant_id]
        path = request.url.path
        if path == "/3/companyinformation":
            company = {"CompanyName": name, "OrganizationNumber": number}
            return httpx2.Response(
                200, json={"CompanyInformation": company | {"DatabaseNumber": tenant_id}}
            )
        if path == "/3/settings/company":
            company = {"Name": name, "OrganizationNumber": number, "DatabaseNumber": tenant_id}
            return httpx2.Response(200, json={"CompanySettings": company})
        if path == "/3/financialyears":
            return httpx2.Response(200, json={"FinancialYears": [{"Id": 1}]})
        return failed(404, 2000404, "Kan inte hitta det")


def failed(status: int, code: int, message: str) -> httpx2.Response:
    error = {"Error": 1, "Message": message, "Code": code}
    return httpx2.Response(status, json={"ErrorInformation": error})


def busiest(times: list[float], seconds: float = 5.0) -> int:
    """The most calls in any stretch of that many seconds."""
    return max(sum(start <= t < start + seconds for t in times) for start in times)


@pytest.fixture
def fortnox() -> FakeFortnox:
    return FakeFortnox()


# --- Only reading ---


@given(
    method=st.sampled_from(["POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "MERGE"]),
    path=st.sampled_from(["vouchers", "sie/4", "settings/lockedperiod", ""]),
)
def test_nothing_but_get_leaves_the_app(method: str, path: str) -> None:
    fake = FakeFortnox()
    guarded = ReadOnlyTransport(httpx2.MockTransport(fake.answer))
    with pytest.raises(NotReadOnly):
        guarded.handle_request(httpx2.Request(method, API + path))
    assert fake.sent == []


@pytest.mark.parametrize(
    "url",
    [
        "http://api.fortnox.se/3/vouchers",
        "https://api.fortnox.se/2/vouchers",
        "https://api.fortnox.se/3x/vouchers",
        "https://api.fortnox.se/3/../2/vouchers",
        "https://api.fortnox.se:8443/3/vouchers",
        "https://apps.fortnox.se/oauth-v1/token",
        "https://api.fortnox.se.evil.example/3/vouchers",
        "https://api.fortnox.se@evil.example/3/vouchers",
        "https://evil.example/3/vouchers",
    ],
)
def test_no_other_address_is_reached(url: str) -> None:
    fake = FakeFortnox()
    with (
        httpx2.Client(transport=ReadOnlyTransport(httpx2.MockTransport(fake.answer))) as http,
        pytest.raises(NotReadOnly),
    ):
        http.get(url)
    assert fake.sent == []


@given(
    path=st.one_of(
        st.text(max_size=30),
        st.sampled_from(
            ["https://evil.example/3/", "//evil.example/", "../oauth-v1/token", "/../2/", "@evil/"]
        ),
    )
)
def test_whatever_the_path_only_the_api_is_read(path: str) -> None:
    fake = FakeFortnox()
    client = fake.client()
    try:  # noqa: SIM105
        client.get(path)
    except (FortnoxError, NotReadOnly, ValueError):
        pass
    for sent in fake.sent:
        assert sent.url == TOKENS or (sent.method == "GET" and sent.url.startswith(API)), sent


def test_the_client_has_no_other_way_out() -> None:
    public = {name for name in dir(FortnoxClient) if not name.startswith("_")}
    assert public == {"get"}


def test_an_answer_does_not_carry_the_token(fortnox: FakeFortnox) -> None:
    answer = fortnox.client().get("financialyears")
    assert answer.json() == {"FinancialYears": [{"Id": 1}]}
    assert not hasattr(answer, "request")
    assert not [secret for secret in fortnox.secrets if secret in repr(answer)]


def test_parameters_are_sent(fortnox: FakeFortnox) -> None:
    fortnox.answers.append(httpx2.Response(200, content="#FNAMN Å\r\n".encode("cp437")))
    answer = fortnox.client().get("sie/4", {"financialyear": 7})
    assert answer.content == "#FNAMN Å\r\n".encode("cp437")
    assert fortnox.to_api()[-1].url == f"{API}sie/4?financialyear=7"


# --- Tokens ---


def test_a_token_is_used_until_it_runs_out(fortnox: FakeFortnox) -> None:
    app = fortnox.app()
    fortnox.consents.add(101)
    for _ in range(3):
        app.client(101).get("financialyears")
    assert len(fortnox.tokens) == 1
    fortnox.now += 3600
    app.client(101).get("financialyears")
    assert len(fortnox.tokens) == 2


def test_two_companies_never_share_a_token(fortnox: FakeFortnox) -> None:
    fortnox.companies[202] = ("Det andra", "556000-0002")
    fortnox.consents |= {101, 202}
    app = fortnox.app()
    names = [
        app.client(tenant_id).get("companyinformation").json()["CompanyInformation"]["CompanyName"]
        for tenant_id in (101, 202, 101)
    ]
    assert names == ["Testbolaget i Fortnox AB", "Det andra", "Testbolaget i Fortnox AB"]


# --- The limit ---


def test_calls_in_parallel_stay_below_the_limit(fortnox: FakeFortnox) -> None:
    client = fortnox.client()
    with ThreadPoolExecutor(10) as pool:
        for reading in [pool.submit(client.get, "financialyears") for _ in range(80)]:
            reading.result()
    times = [sent.at for sent in fortnox.to_api()]
    assert len(times) == 80
    assert busiest(times) <= 25


def test_one_company_does_not_wait_for_another(fortnox: FakeFortnox) -> None:
    fortnox.companies[202] = ("Det andra", "556000-0002")
    fortnox.consents |= {101, 202}
    app, start = fortnox.app(), fortnox.now
    for tenant_id in (101, 202):
        for _ in range(25):
            app.client(tenant_id).get("financialyears")
    assert fortnox.now == start


@pytest.mark.parametrize(("refusals", "works"), [(3, True), (4, False)])
def test_it_tries_three_times_more_when_fortnox_says_wait(
    fortnox: FakeFortnox, refusals: int, works: bool
) -> None:
    fortnox.answers = [httpx2.Response(429) for _ in range(refusals)]
    client, start = fortnox.client(), fortnox.now
    if works:
        client.get("financialyears")
    else:
        with pytest.raises(FortnoxError) as caught:
            client.get("financialyears")
        assert caught.value.code == "FORTNOX_UNAVAILABLE"
    assert len(fortnox.to_api()) == 4
    assert fortnox.now > start


# --- Errors ---


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (failed(403, 2001101, "Det finns ingen aktiv licens för önskat scope"), "LICENSE_MISSING"),
        (failed(400, 2001103, "Api-licens saknas."), "LICENSE_MISSING"),
        (failed(404, 2000404, "Kan inte hitta det"), "FORTNOX_REFUSED"),
        (httpx2.Response(500), "FORTNOX_UNAVAILABLE"),
        (httpx2.Response(503, text="<html>"), "FORTNOX_UNAVAILABLE"),
    ],
)
def test_an_error_says_what_to_do(fortnox: FakeFortnox, answer: httpx2.Response, code: str) -> None:
    fortnox.answers = [answer]
    with pytest.raises(FortnoxError) as caught:
        fortnox.client().get("financialyears")
    assert caught.value.code == code
    assert caught.value.detail


def test_fortnox_that_does_not_answer_is_an_error(caplog: pytest.LogCaptureFixture) -> None:
    """Neither the message, the cause nor the log quotes the key."""

    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(f"nej: {request.headers['Authorization']}", request=request)

    caplog.set_level(logging.DEBUG)
    settings = FortnoxSettings(CLIENT_ID, CLIENT_SECRET)
    app = Fortnox(settings, transport=httpx2.MockTransport(down))
    with pytest.raises(FortnoxError) as caught:
        app.client(101).get("financialyears")
    assert caught.value.code == "FORTNOX_UNAVAILABLE"
    basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    shown = "".join(traceback.format_exception(caught.value)) + caplog.text + repr(app)
    assert basic not in shown and CLIENT_SECRET not in shown


def test_a_wrong_key_is_an_error_about_the_server(fortnox: FakeFortnox) -> None:
    fortnox.consents.add(101)
    with pytest.raises(FortnoxError) as caught:
        fortnox.app(secret="fel-nyckel").client(101).get("financialyears")
    assert caught.value.code == "NOT_CONFIGURED"
    assert "fel-nyckel" not in str(caught.value)


def test_the_settings_do_not_show_the_key() -> None:
    environ = {"FORTNOX_CLIENT_ID": CLIENT_ID, "FORTNOX_CLIENT_SECRET": f" {CLIENT_SECRET} "}
    settings = FortnoxSettings.from_env(environ)
    assert (settings.client_id, settings.client_secret) == (CLIENT_ID, CLIENT_SECRET)
    assert settings.missing == ()
    assert CLIENT_SECRET not in repr(settings)
    assert FortnoxSettings.from_env({}).missing == ("FORTNOX_CLIENT_ID", "FORTNOX_CLIENT_SECRET")
