"""Acceptance tests for the organisation number, bound to specs/minne/organisationsnummer.feature.

The number is typed in a real terminal, so that the tests see what Emil sees. The command:

* ``python -m my_accountant.admin_number ID ...`` with the ids of every company, which
  ``./admin nummer`` gives it. ``DATABASE_URL`` is the owner of the tables.
* It lists the companies without a number as ``1. Name``, in the order of their names, and
  asks ``Vilket bolag?``, ``Numret:`` and ``Numret igen:``. The numbers are not shown.
* It ends with 0 when the number is saved or none is missing, and otherwise with the reason.
* Without a terminal it refuses, since what is typed could then be seen or saved.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import pty
import select
import subprocess
import sys
import termios
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from conftest import EMIL, ROOT, Claude, Database, Login, Server, ToolFailed, running
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from test_drift import Machine, machine, world

from my_accountant.api.access import Role
from my_accountant.db.session import tenant_session
from my_accountant.memory.profile import CompanyProfile, ProfileStore

__all__ = ["machine", "world"]  # Fixtures.

scenarios("minne/organisationsnummer.feature")

START = "2026-01-01"
PERSONAL_NUMBER = "850101-1236"
FACTS: dict[str, object] = {
    "rakenskapsarets_sista_manad": 12,
    "bokforingsmetod": "kontantmetoden",
    "momsperiod": "kvartal",
    "senarelaggning": "ingen",
    "nettoomsattning": "900 000,00",
    "arbetsgivare": False,
    "preliminarskatt": True,
    "eu_handel": False,
    "over_40_mnkr": False,
}


@dataclass
class Typed:
    """What a command wrote on the terminal, and how it ended."""

    shown: str
    status: int


def in_terminal(
    command: Sequence[str],
    answers: Sequence[tuple[str, str]],
    env: Mapping[str, str],
    cwd: Path = ROOT,
) -> Typed:
    """Run a command in a terminal, and answer each question when it has been asked."""
    ours, theirs = pty.openpty()
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=dict(env),
        stdin=theirs,
        stdout=theirs,
        stderr=theirs,
        start_new_session=True,
        preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
    )
    os.close(theirs)
    shown, seen, waiting = b"", 0, list(answers)
    deadline = time.monotonic() + 120
    try:
        while time.monotonic() < deadline:
            if not select.select([ours], [], [], 1)[0]:
                continue
            try:
                part = os.read(ours, 4096)
            except OSError:  # The other end is closed.
                part = b""
            if not part:
                break
            shown += part
            if waiting and (at := shown.find(waiting[0][0].encode(), seen)) >= 0:
                seen = at + len(waiting[0][0].encode())
                time.sleep(0.3)  # The question comes just before the terminal stops echoing.
                os.write(ours, waiting.pop(0)[1].encode() + b"\n")
        status = process.wait(timeout=10)
    finally:
        process.kill()
        os.close(ours)
    return Typed(shown.decode(), status)


@dataclass
class Ctx:
    server: Server
    tenant: UUID
    claude: Claude
    number: str = PERSONAL_NUMBER
    answer: dict[str, Any] = field(default_factory=lambda: {})
    failure: ToolFailed | None = None
    typed: Typed = field(default_factory=lambda: Typed("", 0))

    def save(self, *facts: dict[str, object]) -> dict[str, Any]:
        proposal = self.claude.change(
            "foresla_bolagsuppgifter", uppgifter=list(facts), anledning="Nytt bolag"
        )
        return self.claude.change("godkann_bolagsuppgifter", forslag=proposal["forslag"])

    def onboard(self, form: str = "enskild firma") -> None:
        dated = [{"uppgift": n, "varde": v, "fran": START} for n, v in FACTS.items()]
        self.save({"uppgift": "bolagsform", "varde": form}, *dated)

    def history(self) -> tuple[CompanyProfile, ...]:
        with tenant_session(self.server.db.app, self.tenant) as conn:
            return ProfileStore(conn).history()

    def command(self, *tenants: UUID) -> tuple[list[str], dict[str, str]]:
        # Not the superuser of the tests, who would see every company at once.
        url = self.server.db.app.url.render_as_string(hide_password=False)
        ids = [str(tenant) for tenant in tenants or (self.tenant,)]
        return (
            [sys.executable, "-m", "my_accountant.admin_number", *ids],
            os.environ | {"DATABASE_URL": url, "PYTHONPATH": str(ROOT / "src")},
        )

    def type(self, *answers: str, tenants: Sequence[UUID] = ()) -> Typed:
        """Answer the questions of the command, in order."""
        command, env = self.command(*tenants)
        questions = ("Vilket bolag?", "Numret:", "Numret igen:")
        self.typed = in_terminal(command, list(zip(questions, answers, strict=False)), env)
        return self.typed


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        yield server


@pytest.fixture
def ctx(server: Server, caplog: pytest.LogCaptureFixture) -> Ctx:
    caplog.set_level(logging.INFO)
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    return Ctx(server, tenant, Claude(server, tenant))


# --- Scenarios ---


@given("en enskild firma utan uppgifter")
def _(ctx: Ctx) -> None:
    assert ctx.history() == ()


@given("en enskild firma med uppgifter")
@given("en enskild firma med uppgifter men utan organisationsnummer")
@when("alla obligatoriska uppgifter utom organisationsnumret föreslås och godkänns")
def _(ctx: Ctx) -> None:
    ctx.onboard()
    assert [profile.organisation_number for profile in ctx.history()] == [None]


@given("ett aktiebolag med uppgifter men utan organisationsnummer")
def _(ctx: Ctx) -> None:
    ctx.onboard("aktiebolag")
    ctx.number = "556000-0001"


@given("en enskild firma med inlagt nummer")
def _(ctx: Ctx) -> None:
    ctx.onboard()
    assert ctx.type("1", ctx.number, ctx.number).status == 0


@when("organisationsnumret föreslås")
def _(ctx: Ctx) -> None:
    with pytest.raises(ToolFailed) as caught:
        ctx.save({"uppgift": "organisationsnummer", "varde": ctx.number})
    ctx.failure = caught.value


@when("organisationsnumret föreslås och godkänns")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.save({"uppgift": "organisationsnummer", "varde": ctx.number})


@when("Emil skriver in numret två gånger på servern")
def _(ctx: Ctx) -> None:
    ctx.type("1", ctx.number, ctx.number)


@when("Emil skriver in ett nummer med fel kontrollsiffra")
def _(ctx: Ctx) -> None:
    ctx.number = "850101-1237"
    ctx.type("1", ctx.number, ctx.number)


@when("bolagets uppgifter visas")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.claude.use("visa_bolagsuppgifter")


@then("visar kalendern bolagets frister")
def _(ctx: Ctx) -> None:
    rows = ctx.claude.use("visa_kalender", fran="2027-01-01", till="2027-12-31")["rader"]
    assert {"moms", "årsbokslut"} <= {row["aktivitet"] for row in rows}


@then(parsers.parse('nekas det med felet "{code}" och inget sparas'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.failure is not None
    assert [error["code"] for error in ctx.failure.problem["errors"]] == [code]
    assert len(ctx.history()) == 1
    with ctx.server.db.owner.begin() as conn:
        for table in ("profile_proposals", "idempotent_requests"):
            query = text(f"SELECT coalesce(string_agg(t::text, ''), '') FROM {table} t")
            assert "850101" not in conn.execute(query).scalar_one()


@then("felet säger hur numret läggs in men upprepar det inte")
def _(ctx: Ctx, caplog: pytest.LogCaptureFixture) -> None:
    assert "./admin nummer" in str(ctx.failure)
    assert "850101" not in str(ctx.failure) + caplog.text


@then("visas numret bland bolagets uppgifter")
def _(ctx: Ctx) -> None:
    assert ctx.answer["uppgifter"]["organisationsnummer"] == ctx.number
    shown = ctx.claude.use("visa_bolagsuppgifter")
    assert shown["uppgifter"]["organisationsnummer"] == ctx.number


@then("har företagsprofilen en ny version med numret")
def _(ctx: Ctx) -> None:
    assert ctx.typed.status == 0, ctx.typed.shown
    first, second = ctx.history()
    assert (first.organisation_number, second.organisation_number) == (None, ctx.number)
    assert (second.version, second.vat_period) == (2, first.vat_period)


@then("numret syns varken i utskriften eller i loggen")
def _(ctx: Ctx, caplog: pytest.LogCaptureFixture) -> None:
    assert "Testbolaget" in ctx.typed.shown
    assert "850101" not in ctx.typed.shown + caplog.text


@then("säger kommandot att numret är fel och inget sparas")
def _(ctx: Ctx) -> None:
    assert ctx.typed.status != 0
    assert "kontrollsiffran" in ctx.typed.shown.lower()
    assert "850101" not in ctx.typed.shown
    assert len(ctx.history()) == 1


@then("säger svaret att numret är inlagt, utan att visa det")
def _(ctx: Ctx) -> None:
    assert ctx.answer["uppgifter"]["organisationsnummer"] == "inlagt"
    assert "organisationsnummer" not in {m["uppgift"] for m in ctx.answer["saknas"]}
    changed = ctx.save({"uppgift": "bransch", "varde": "Konsult"})
    assert "850101" not in str(ctx.answer) + str(changed)


# --- The command ---


@pytest.mark.parametrize(
    ("answers", "problem"),
    [
        (("1", PERSONAL_NUMBER, "850101-1244"), "olika"),
        (("1", "850101-12", "850101-12"), "NNNNNN-NNNN"),
        (("2",), "bolag"),
        (("0",), "bolag"),
        (("ett",), "bolag"),
    ],
)
def test_a_mistake_saves_nothing(ctx: Ctx, answers: tuple[str, ...], problem: str) -> None:
    ctx.onboard()
    typed = ctx.type(*answers)
    assert typed.status != 0
    # What follows the last question is the reason.
    assert problem in typed.shown.rpartition("?" if len(answers) == 1 else "igen:")[2]
    assert "850101" not in typed.shown and "Traceback" not in typed.shown
    assert len(ctx.history()) == 1


def test_a_company_without_facts_needs_them_first(ctx: Ctx) -> None:
    typed = ctx.type("1")
    assert typed.status != 0
    assert "uppgifter" in typed.shown.rpartition("?")[2]
    assert ctx.history() == ()


def test_only_companies_without_a_number_are_listed(ctx: Ctx) -> None:
    ctx.onboard()
    others = [ctx.server.db.new_tenant() for _ in range(2)]
    with ctx.server.db.owner.begin() as conn:
        for tenant, name in zip((ctx.tenant, *others), ("Beta", "Alfa", "Gamma"), strict=True):
            conn.execute(
                text("UPDATE tenants SET name = :name WHERE tenant_id = :id"),
                {"name": name, "id": tenant},
            )
    everyone = (ctx.tenant, *others)
    typed = ctx.type("2", ctx.number, ctx.number, tenants=everyone)
    assert typed.status == 0
    assert "1. Alfa" in typed.shown and "2. Beta" in typed.shown and "3. Gamma" in typed.shown
    assert ctx.history()[-1].organisation_number == ctx.number
    typed = ctx.type("7", tenants=everyone)
    assert "1. Alfa" in typed.shown and "2. Gamma" in typed.shown
    assert "Beta" not in typed.shown
    typed = ctx.type(tenants=[ctx.tenant])
    assert typed.status == 0 and "Vilket" not in typed.shown


def test_nothing_is_read_without_a_terminal(ctx: Ctx) -> None:
    ctx.onboard()
    command, env = ctx.command()
    typed = "\n".join(("1", ctx.number, ctx.number, "")).encode()
    done = subprocess.run(command, env=env, cwd=ROOT, input=typed, capture_output=True)
    assert done.returncode != 0
    assert "terminal" in (done.stdout + done.stderr).decode()
    assert len(ctx.history()) == 1


def test_the_command_works_on_the_server(machine: Machine) -> None:
    """As the owner of the tables, who only sees one company at a time."""
    names = ("Firma Ett", "Firma Två")
    ids = [
        machine.do("./admin", "bolag", name).decode().splitlines()[0].removeprefix("Id: ")
        for name in names
    ]
    dated = {
        "year_end_month": 12,
        "accounting_method": "CASH",
        "vat_period": "YEAR",
        "booking_deferral": "NONE",
        "normal_turnover": 90_000_000,
        "is_employer": False,
        "has_preliminary_tax": True,
        "eu_trade": False,
        "large_taxpayer": False,
    }
    facts = {name: [{"valid_from": START, "value": value}] for name, value in dated.items()}
    saved = json.dumps({"company_form": "EF"} | facts)
    machine.sql(
        "WITH p AS (INSERT INTO profile_proposals (tenant_id, id, based_on, changes, reason,"
        f" proposed_by, proposed_at) VALUES ('{ids[1]}', gen_random_uuid(), 0, '[]', 'Test',"
        " 'Test', now()) RETURNING id) INSERT INTO company_profiles (tenant_id, version,"
        f" proposal_id, fields, approved_by, approved_at) SELECT '{ids[1]}', 1, id, '{saved}',"
        " 'Test', now() FROM p"
    )
    show = "import json, os; print(json.dumps(dict(os.environ)))"
    env = json.loads(machine.do(sys.executable, "-c", show))
    answers = [("Vilket bolag?", "2"), ("Numret:", PERSONAL_NUMBER), ("igen:", PERSONAL_NUMBER)]
    typed = in_terminal(["./admin", "nummer"], answers, env, machine.folder / "drift")
    assert typed.status == 0, typed.shown
    assert "1. Firma Ett" in typed.shown and "2. Firma Två" in typed.shown
    assert "850101" not in typed.shown
    number = "SELECT fields ->> 'organisation_number' FROM company_profiles WHERE version = 2"
    assert machine.sql(number) == PERSONAL_NUMBER
    assert "850101" not in machine.do("docker", "compose", "logs", "--no-color").decode()
