"""The key to the login service, against a copy of the part of Auth0 that is used."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from conftest import Auth0 as FakeAuth0

from my_accountant.api.config import CreationSettings
from my_accountant.api.errors import ApiError
from my_accountant.api.login_service import Auth0

ADDRESS = "https://bok.example/bolag/7d1f0c1e-0000-4000-8000-000000000001/mcp"


@pytest.fixture
def fake() -> Iterator[FakeAuth0]:
    fake = FakeAuth0()
    yield fake
    fake.server.shutdown()


@pytest.fixture
def service(fake: FakeAuth0) -> Auth0:
    return Auth0(fake.url, fake.client_id, fake.client_secret)


def refused(service: Auth0) -> ApiError:
    with pytest.raises(ApiError) as caught:
        service.add_address(ADDRESS, "Exempel AB")
    return caught.value


def test_an_address_lets_claude_in(fake: FakeAuth0, service: Auth0) -> None:
    service.add_address(ADDRESS, "Exempel AB")
    assert fake.lets_claude_in(ADDRESS)
    assert fake.apis[ADDRESS]["name"] == "Exempel AB"


def test_an_address_can_be_added_again(fake: FakeAuth0, service: Auth0) -> None:
    for _ in range(3):
        service.add_address(ADDRESS, "Exempel AB")
    assert (len(fake.apis), len(fake.grants)) == (1, 1)


def test_an_interruption_between_the_steps_is_made_up_for(fake: FakeAuth0, service: Auth0) -> None:
    fake.broken_path = "/api/v2/client-grants"
    assert refused(service).code == "LOGIN_UNAVAILABLE"
    assert not fake.lets_claude_in(ADDRESS)
    fake.broken_path = ""
    service.add_address(ADDRESS, "Exempel AB")
    assert fake.lets_claude_in(ADDRESS)


def test_an_address_that_was_added_wrongly_is_not_taken_for_done(
    fake: FakeAuth0, service: Auth0
) -> None:
    fake.apis[ADDRESS] = {"identifier": ADDRESS, "signing_alg": "HS256"}
    assert refused(service).code == "LOGIN_REFUSED"


def test_a_grant_that_does_not_let_claude_in_is_not_taken_for_done(
    fake: FakeAuth0, service: Auth0
) -> None:
    fake.grants.append({"audience": ADDRESS, "client_id": "annan", "subject_type": "client"})
    assert refused(service).code == "LOGIN_REFUSED"


@pytest.mark.parametrize("name", ["<b>Bolaget</b> AB", "Å" * 300, "<>"])
def test_any_name_can_be_used(fake: FakeAuth0, service: Auth0, name: str) -> None:
    service.add_address(ADDRESS, name)
    assert fake.lets_claude_in(ADDRESS)


def test_the_service_is_down(fake: FakeAuth0, service: Auth0) -> None:
    fake.down = True
    assert (refused(service).status, refused(service).code) == (503, "LOGIN_UNAVAILABLE")


def test_nothing_answers_at_the_address_of_the_service() -> None:
    service = Auth0("http://127.0.0.1:1/", "bok-server", "hemlig-nyckel")
    assert refused(service).code == "LOGIN_UNAVAILABLE"


def test_the_limit_is_told_apart_from_other_refusals(fake: FakeAuth0, service: Auth0) -> None:
    fake.limit = 0
    assert refused(service).code == "LOGIN_LIMIT_REACHED"


def test_a_refused_key_is_never_repeated(fake: FakeAuth0) -> None:
    error = refused(Auth0(fake.url, fake.client_id, "fel-hemlighet"))
    assert error.code == "LOGIN_REFUSED"
    assert "fel-hemlighet" not in error.detail
    assert "AUTH_ADMIN_CLIENT_SECRET" in error.detail


# --- The settings ---

ENVIRON = {
    "AUTH_ISSUER": "https://login.example/",
    "AUTH_ADMIN_CLIENT_ID": "bok-server",
    "AUTH_ADMIN_CLIENT_SECRET": "hemlig-nyckel",
    "FAR_SKAPA_BOLAG": " email|1, email|2 ,",
}


def test_the_settings_are_read() -> None:
    settings = CreationSettings.from_env(ENVIRON)
    assert settings.creators == {"email|1", "email|2"}
    assert settings.missing == ()
    assert "hemlig-nyckel" not in repr(settings)


def test_missing_settings_do_not_stop_the_start() -> None:
    settings = CreationSettings.from_env({"AUTH_ISSUER": "https://login.example/"})
    assert settings.creators == frozenset()
    assert settings.missing == ("AUTH_ADMIN_CLIENT_ID", "AUTH_ADMIN_CLIENT_SECRET")
