"""Acceptance tests for the fetch from Fortnox, bound to specs/fortnox/hamtning.feature.

Claude is reached through the MCP server, and Fortnox is the stand-in in ``test_client.py``
with books added. The shape of the answers, where the spec is silent:

* ``hamta_fran_fortnox()`` answers ``hamtat`` (when it was fetched, in Swedish time),
  ``rakenskapsar`` (the last day of every year, which the other tools accept as a year),
  ``nya`` and ``andrade`` (how many vouchers), ``forsvunna`` (each with ``nummer``,
  ``rakenskapsar``, ``bokforingsdag`` and ``beskrivning``) and ``last_till_och_med``.
* ``fetch_tools.sync_engine`` is the dependency that logs in with the role ``sync``. Without
  ``DATABASE_SYNC_URL`` the application starts, and only this tool answers ``NOT_CONFIGURED``.
* A file that cannot be read is ``INVALID_FILE``, and a company without a single financial
  year in Fortnox is ``NO_YEARS``. An answer from Fortnox that is not what it should be is
  ``FORTNOX_UNAVAILABLE``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx2
import pytest
from conftest import AUDITOR, EMIL, Claude, Database, Login, Server, running
from hypothesis import given as for_all
from hypothesis import settings
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from test_client import FakeFortnox, failed
from test_connection import Ctx as Connection
from test_connection import new_ctx
from test_sie_reader import (
    Amounts,
    booked,
    many_vouchers,
    opening_balances,
    row,
    sie,
    totals,
    trans,
    voucher_lines,
)

from my_accountant.api.access import Role
from my_accountant.db.copy import FetchedVoucher, LedgerCopy, OpeningBalancesMissing, YearNotFetched
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.session import tenant_session
from my_accountant.fortnox.sie_reader import SieVoucher
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.mcp import fetch_tools

scenarios("fortnox/hamtning.feature")

TOOL = "hamta_fran_fortnox"
BANK = AccountNumber(1930)
NUMBER = "556000-0001"


@dataclass
class Year:
    """One financial year in Fortnox."""

    start: date
    end: date
    vouchers: list[SieVoucher] = field(default_factory=lambda: list[SieVoucher]())
    opening: Amounts | None = None
    closing: Amounts | None = None
    """What the file says instead of what the vouchers give."""
    extra: list[str] = field(default_factory=lambda: list[str]())
    attached: list[str] = field(default_factory=lambda: list[str]())
    names: Mapping[int, str] = field(default_factory=lambda: dict[int, str]())
    file: bytes | None = None

    def sie(self) -> bytes:
        return self.file or sie(
            self.vouchers,
            start=self.start,
            end=self.end,
            opening=self.opening,
            closing=self.closing,
            names=self.names,
            extra=self.extra,
        )


def calendar(year: int, *vouchers: SieVoucher, opening: Amounts | None = None) -> Year:
    return Year(date(year, 1, 1), date(year, 12, 31), list(vouchers), opening)


def in_year(year: int, number: str = "A1", ore: int = 50000) -> SieVoucher:
    return booked(number, ore, date(year, 2, 10))


@dataclass
class Books(FakeFortnox):
    """Fortnox with books. The id of a year is its place in the list, counted from 1."""

    years: list[Year] = field(default_factory=lambda: list[Year]())
    locked: object = field(default_factory=lambda: {"LockedPeriod": {"EndDate": None}})
    before: Callable[[str], httpx2.Response | None] = lambda path: None
    """Is told about every call to the API, and can answer it."""

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        # Outside the lock of the stand-in, so that a test can hold one company's answer.
        if request.url.host == "api.fortnox.se":
            instead = self.before(request.url.path.removeprefix("/3/"))
            if instead is not None:
                return instead
        return super().answer(request)

    def _read(self, request: httpx2.Request) -> httpx2.Response:
        usual = super()._read(request)
        if usual.status_code == 401:
            return usual
        params = dict(request.url.params)
        match request.url.path.removeprefix("/3/"):
            case "financialyears":
                found = [
                    {"Id": number, "FromDate": f"{year.start}", "ToDate": f"{year.end}"}
                    for number, year in enumerate(self.years, 1)
                ]
                # Fortnox does not promise any order.
                return page("FinancialYears", found[::-1], params)
            case "sie/4":
                return httpx2.Response(200, content=self._year(params).sie())
            case "settings/lockedperiod":
                return httpx2.Response(200, json=self.locked)
            case "voucherfileconnections":
                numbers = [VoucherNumber.parse(n) for n in self._year(params).attached]
                files = [
                    {
                        "FileId": f"fil-{place}",
                        "VoucherSeries": number.series,
                        "VoucherNumber": str(number.number),
                        "VoucherYear": int(params["financialyear"]),
                    }
                    for place, number in enumerate(numbers)
                ]
                return page("VoucherFileConnections", files, params)
            case _:
                return usual

    def _year(self, params: Mapping[str, str]) -> Year:
        return self.years[int(params["financialyear"]) - 1]


def page(name: str, found: Sequence[object], params: Mapping[str, str]) -> httpx2.Response:
    """One page of a list, 100 long unless something else is asked for."""
    limit, number = int(params.get("limit", 100)), int(params.get("page", 1))
    assert 1 <= limit <= 500
    pages = max(1, -(-len(found) // limit))
    meta = {"@TotalResources": len(found), "@TotalPages": pages, "@CurrentPage": number}
    shown = found[(number - 1) * limit : number * limit]
    return httpx2.Response(200, json={"MetaInformation": meta, name: shown})


@dataclass
class Ctx:
    company: Connection
    fake: Books
    answer: dict[str, Any] = field(default_factory=lambda: {})
    before: list[tuple[object, ...]] = field(default_factory=lambda: [])
    other: Ctx | None = None
    missing: Exception | None = None

    @property
    def code(self) -> str:
        return self.company.code

    @property
    def message(self) -> str:
        return self.company.message

    def fetch(self) -> dict[str, Any]:
        """The answer, or an error that is kept."""
        self.answer = self.company.tool(TOOL)
        return self.answer

    def fetched(self) -> dict[str, Any]:
        answer = self.fetch()
        assert self.code == "", self.message
        return answer

    def read[T](self, question: Callable[[LedgerCopy], T]) -> T:
        with tenant_session(self.company.server.db.app, self.company.tenant) as conn:
            return question(LedgerCopy(conn))

    def years(self) -> tuple[FinancialYear, ...]:
        return self.read(lambda copy: copy.financial_years())

    def year(self, end: int = 2026) -> FinancialYear:
        [year] = [year for year in self.years() if year.end.year == end]
        return year

    def about[T](self, question: Callable[[LedgerCopy, FinancialYear], T], end: int = 2026) -> T:
        """What the copy says about the year that ends then."""
        year = self.year(end)
        return self.read(lambda copy: question(copy, year))

    def numbers(self, end: int = 2026) -> list[str]:
        return [str(v.number) for v in self.about(LedgerCopy.vouchers, end)]

    def find(self, number: str, end: int = 2026) -> FetchedVoucher | None:
        year, wanted = self.year(end), VoucherNumber.parse(number)
        return self.read(lambda copy: copy.find(year, wanted))

    def everything(self) -> list[tuple[object, ...]]:
        """The whole copy, as it is saved."""
        with self.company.server.db.owner.connect() as conn:
            return [
                (table, *found)
                for table in COPY_TABLES
                for found in conn.execute(
                    text(f'SELECT t::text FROM "{table}" t WHERE tenant_id = :id ORDER BY 1'),
                    {"id": self.company.tenant},
                )
            ]

    def new_company(self, connected: bool = True, form: CompanyForm | None = CompanyForm.AB) -> Ctx:
        """The same application and Fortnox, for one more company."""
        there = len(self.fake.companies) + 101
        self.fake.companies[there] = ("Ett till AB", NUMBER)
        other = Ctx(self.company.other(), self.fake)
        if form:
            other.company.profile(form, None)
        if connected:
            other.company.connect(there)
        return other


COPY_TABLES = (
    "ledger_state",
    "financial_years",
    "vouchers",
    "voucher_rows",
    "accounts",
    "opening_balances",
    "attached_vouchers",
)


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        server.app.dependency_overrides[fetch_tools.sync_engine] = lambda: db.sync
        yield server


@pytest.fixture
def bare(server: Server) -> Ctx:
    """A company that is neither connected nor described."""
    with server.db.owner.begin() as conn:  # the companies in Fortnox are the same in every test
        conn.execute(text("DELETE FROM fortnox_connections"))
    fake = Books(years=[calendar(2026)])
    return Ctx(new_ctx(server, fake, fake.app()), fake)


@pytest.fixture
def ctx(bare: Ctx) -> Ctx:
    """A limited company that is connected, with one empty year in Fortnox."""
    bare.company.profile(CompanyForm.AB, NUMBER)
    bare.company.connect()
    return bare


# --- Scenarios ---


@given(parsers.parse('verifikationen "{number}" som bokförts direkt i Fortnox'))
def _(ctx: Ctx, number: str) -> None:
    ctx.fake.years[0].vouchers.append(booked(number))


@given("räkenskapsåren 2024, 2025 och 2026 i Fortnox")
def _(ctx: Ctx) -> None:
    ctx.fake.years = [
        calendar(year, in_year(year, f"A{year}", year)) for year in (2024, 2025, 2026)
    ]


@given("en kopia som hämtades för tre dagar sedan")
def _(ctx: Ctx) -> None:
    ctx.fake.years[0].vouchers.append(booked("A1"))
    ctx.fetched()
    ctx.fake.now += 3 * 24 * 3600
    ctx.fake.sent.clear()


@given("tenant A och tenant B som båda är kopplade till Fortnox")
def _(ctx: Ctx) -> None:
    ctx.fake.years[0].vouchers.append(booked("A1"))
    ctx.other = ctx.new_company()
    ctx.fake.sent.clear()


@given("en kopia från i går")
def _(ctx: Ctx) -> None:
    ctx.fake.years = [
        calendar(2025, in_year(2025), opening={1930: 100}),
        calendar(2026, booked("A1")),
    ]
    ctx.fetched()
    ctx.before = ctx.everything()
    ctx.fake.now += 24 * 3600


@given(parsers.parse("en SIE-fil där konto {account:d} skiljer {amount} från sin utgående balans"))
def _(ctx: Ctx, account: int, amount: str) -> None:
    ctx.fake.years[0].vouchers.append(booked("A1"))
    ctx.fetched()
    ctx.before = ctx.everything()
    ctx.fake.years[0].vouchers.append(booked("A2"))
    ctx.fake.years[0].closing = {account: -100000 + Money.parse(amount).ore}


@given(parsers.parse('"{number}" i kopian som inte längre finns i Fortnox'))
def _(ctx: Ctx, number: str) -> None:
    ctx.fake.years[0].vouchers = [booked("A11", 700), booked(number, text="Frimärken")]
    ctx.fetched()
    assert ctx.numbers() == ["A11", number]
    ctx.fake.years[0].vouchers.pop()


@given("en verifikation med en struken rad och en tillagd rad")
def _(ctx: Ctx) -> None:
    rows = [
        trans(6250, 40000, kind="BTRANS"),
        trans(6250, 50000, kind="RTRANS"),
        trans(6250, 50000),
        trans(1930, -50000),
    ]
    year = ctx.fake.years[0]
    year.extra = voucher_lines("A1", date(2026, 2, 10), "Porto", *rows)
    year.closing = {6250: 50000, 1930: -50000}


@given(parsers.parse("att konto {account:d} har ingående balans {amount} för {year:d}"))
def _(ctx: Ctx, account: int, amount: str, year: int) -> None:
    ctx.fake.years = [calendar(year, in_year(year), opening={account: Money.parse(amount).ore})]


@given("en SIE-fil för 2027 utan ingående balanser")
def _(ctx: Ctx) -> None:
    ctx.fake.years = [
        calendar(2026, booked("A1"), opening={1930: 100000}),
        calendar(2027, in_year(2027)),
    ]


@given(parsers.parse('en verifikation med texten "{description}"'))
def _(ctx: Ctx, description: str) -> None:
    ctx.fake.years[0].vouchers.append(booked("A1", text=description))


@given("en hämtning som pågår för bolaget", target_fixture="running_fetch")
def _(ctx: Ctx) -> Iterator[Held]:
    with ThreadPoolExecutor(1) as pool:
        held = Held(pool, ctx)
        yield held
        held.finish()


@given("ett bolag utan koppling till Fortnox")
def _(ctx: Ctx) -> None:
    ctx.company = ctx.new_company(connected=False).company
    ctx.fake.sent.clear()


@given("en användare med rollen läsare")
def _(ctx: Ctx) -> None:
    ctx.company.server.role(ctx.company.tenant, AUDITOR, Role.READER)
    ctx.company.claude = Claude(ctx.company.server, ctx.company.tenant, AUDITOR)
    ctx.fake.sent.clear()


@when("Emil ber om en hämtning")
@when("den hämtas")
@when("Emil ber om en till")
@when("användaren ber om en hämtning")
@when("Emil ber om en hämtning i tenant A")
def _(ctx: Ctx) -> None:
    ctx.fetch()


@when("Emil frågar om ett saldo")
def _(ctx: Ctx) -> None:
    ctx.answer = ctx.company.claude.use("visa_saldo", konton=["6250"], rakenskapsar=2026)


@when("hämtningen avbryts halvvägs")
def _(ctx: Ctx) -> None:
    ctx.fake.years[0].vouchers.append(in_year(2025, "A2"))
    files = 0

    def second_file_fails(path: str) -> httpx2.Response | None:
        nonlocal files
        files += path == "sie/4"
        return httpx2.Response(500) if files == 2 else None

    ctx.fake.before = second_file_fails
    ctx.fetch()
    assert (files, ctx.code) == (2, "FORTNOX_UNAVAILABLE")


@when(parsers.parse("Emil har hämtat och någon frågar efter ingående balans för {account:d}"))
def _(ctx: Ctx, account: int) -> None:
    ctx.fetched()
    assert ctx.about(lambda c, year: c.opening_balances(year)) == {
        AccountNumber(account): Money(100000)
    }
    with pytest.raises(OpeningBalancesMissing) as caught:
        ctx.about(lambda copy, year: copy.opening_balances(year), 2027)
    ctx.missing = caught.value


@then(parsers.parse('finns "{number}" i kopian'))
def _(ctx: Ctx, number: str) -> None:
    assert ctx.code == "", ctx.message
    found = ctx.find(number)
    assert found is not None
    assert (found.rows, found.description) == ((row(6250, 50000), row(1930, -50000)), "Porto")
    assert ctx.answer["nya"] == 1


@then("finns alla tre åren i kopian med sina verifikationer")
def _(ctx: Ctx) -> None:
    assert [year.end.year for year in ctx.years()] == [2024, 2025, 2026]
    for year in (2024, 2025, 2026):
        assert ctx.numbers(year) == [f"A{year}"]
    assert ctx.answer["rakenskapsar"] == ["2024-12-31", "2025-12-31", "2026-12-31"]
    assert ctx.answer["nya"] == 3


@then("görs inget anrop till Fortnox")
def _(ctx: Ctx) -> None:
    assert ctx.answer["poster"][0]["saldo"] == "500,00"
    assert ctx.fake.sent == []


@then("visar svaret när kopian hämtades")
def _(ctx: Ctx) -> None:
    shown = datetime.fromisoformat(ctx.answer["hamtat"])
    assert shown == datetime.fromtimestamp(ctx.fake.now - 3 * 24 * 3600, UTC)


@then("hämtas bara tenant A")
def _(ctx: Ctx) -> None:
    assert ctx.other is not None
    assert ctx.numbers() == ["A1"]
    assert ctx.other.everything() == []
    used = {tenant for tenant, _ in ctx.fake.tokens.values()}
    assert len(ctx.fake.to_api()) == 4 and 101 in used


@then("är kopian från i går oförändrad")
@then("är kopian oförändrad")
def _(ctx: Ctx) -> None:
    assert ctx.before
    assert ctx.everything() == ctx.before


@then(parsers.parse('blir felet "DOES_NOT_ADD_UP" med konto {account} och {amount}'))
def _(ctx: Ctx, account: str, amount: str) -> None:
    assert ctx.code == "DOES_NOT_ADD_UP"
    assert account in ctx.message and amount in ctx.message
    assert "2026-01-01–2026-12-31" in ctx.message
    assert "6250" not in ctx.message


@then(parsers.parse('säger svaret att "{number}" har försvunnit'))
def _(ctx: Ctx, number: str) -> None:
    assert ctx.answer["forsvunna"] == [
        {
            "nummer": number,
            "rakenskapsar": "2026-12-31",
            "bokforingsdag": "2026-02-10",
            "beskrivning": "Frimärken",
        }
    ]
    assert (ctx.answer["nya"], ctx.answer["andrade"]) == (0, 0)


@then(parsers.parse('finns "{number}" kvar i historiken men inte i saldona'))
def _(ctx: Ctx, number: str) -> None:
    year, wanted = ctx.year(), VoucherNumber.parse(number)
    assert len(ctx.read(lambda copy: copy.history(year, wanted))) == 1
    assert ctx.numbers() == ["A11"]
    assert ctx.read(lambda copy: copy.balances(year))[BANK] == Money(-700)


@then("har den bara de rader som gäller")
def _(ctx: Ctx) -> None:
    found = ctx.find("A1")
    assert found is not None
    assert found.rows == (row(6250, 50000), row(1930, -50000))


@then(parsers.parse("är den ingående balansen för {account:d} {amount}"))
def _(ctx: Ctx, account: int, amount: str) -> None:
    balances = ctx.about(lambda copy, year: copy.opening_balances(year))
    assert balances[AccountNumber(account)] == Money.parse(amount)
    assert balances[AccountNumber(1510)] == Money(0)


@then("blir svaret att den saknas, inte noll")
def _(ctx: Ctx) -> None:
    assert ctx.missing is not None
    assert "ingående balans" in str(ctx.missing) and "2027" in str(ctx.missing)


@then("är texten oförändrad")
def _(ctx: Ctx) -> None:
    found = ctx.find("A1")
    assert found is not None
    assert found.description == "Årsavgift för bredband på Öland"


@then(parsers.parse('blir felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.code == code
    assert ctx.message
    if code != "FETCH_RUNNING":
        assert ctx.fake.sent == []


# --- One at a time ---


class Held:
    """A fetch that waits at Fortnox until it is let go."""

    def __init__(self, pool: ThreadPoolExecutor, ctx: Ctx) -> None:
        self._ctx = ctx
        self._waiting, self._go_on = threading.Event(), threading.Event()
        self.calls = 0

        def hold(path: str) -> None:
            self.calls += path == "financialyears"
            if path == "financialyears" and not self._waiting.is_set():
                self._waiting.set()
                assert self._go_on.wait(30)

        ctx.fake.before = hold
        # A chat of its own, since the running one has an answer to wait for.
        claude = Claude(ctx.company.server, ctx.company.tenant)
        self._answer = pool.submit(claude.use, TOOL, anrop_id="den-som-pagar")
        assert self._waiting.wait(30)

    def finish(self) -> dict[str, Any]:
        self._go_on.set()
        return self._answer.result(30)


def test_the_running_fetch_is_not_disturbed_and_another_can_follow(ctx: Ctx) -> None:
    ctx.fake.years[0].vouchers.append(booked("A1"))
    with ThreadPoolExecutor(1) as pool:
        held = Held(pool, ctx)
        ctx.fetch()
        assert ctx.code == "FETCH_RUNNING"
        assert held.finish()["nya"] == 1
    assert ctx.fetched()["nya"] == 0


def test_one_company_does_not_stop_another(ctx: Ctx) -> None:
    other = ctx.new_company()
    with ThreadPoolExecutor(1) as pool:
        held = Held(pool, ctx)
        assert other.fetched()["rakenskapsar"] == ["2026-12-31"]
        held.finish()


def test_the_same_request_again_does_not_fetch_again(ctx: Ctx) -> None:
    first = ctx.company.claude.use(TOOL, anrop_id="samma")
    ctx.fake.sent.clear()
    assert ctx.company.claude.use(TOOL, anrop_id="samma") == first
    assert ctx.fake.sent == []


def test_a_fetch_that_failed_can_be_tried_again(ctx: Ctx) -> None:
    ctx.fake.answers = [httpx2.Response(500)]
    ctx.fetch()
    assert ctx.code == "FORTNOX_UNAVAILABLE"
    ctx.fetched()


# --- What is read, and when ---


def test_every_call_is_a_read_of_what_the_spec_names(ctx: Ctx) -> None:
    ctx.fake.years = [calendar(2025), calendar(2026)]
    ctx.fake.sent.clear()
    ctx.fetched()
    paths = [sent.url.removeprefix("https://api.fortnox.se/3/") for sent in ctx.fake.to_api()]
    assert {sent.method for sent in ctx.fake.to_api()} == {"GET"}
    assert {path.partition("?")[0] for path in paths} == {
        "financialyears",
        "sie/4",
        "settings/lockedperiod",
        "voucherfileconnections",
    }
    assert {"sie/4?financialyear=1", "sie/4?financialyear=2"} <= set(paths)


def test_the_answer_says_when_and_what_is_locked(ctx: Ctx) -> None:
    ctx.fake.locked = {"LockedPeriod": {"EndDate": "2026-01-31"}}
    answer = ctx.fetched()
    now = datetime.fromtimestamp(ctx.fake.now, ZoneInfo("Europe/Stockholm"))
    assert answer == {
        "hamtat": now.isoformat(timespec="seconds"),
        "rakenskapsar": ["2026-12-31"],
        "nya": 0,
        "andrade": 0,
        "forsvunna": [],
        "last_till_och_med": "2026-01-31",
    }
    assert ctx.read(lambda copy: copy.locked_through()) == date(2026, 1, 31)
    assert ctx.read(lambda copy: copy.last_fetched_at()) == now
    assert ctx.about(lambda copy, year: copy.complete_as_of(year)) == now


def test_the_copy_is_complete_as_of_when_the_reading_began(ctx: Ctx) -> None:
    """What is booked while Fortnox is being read may be missing."""
    began = ctx.fake.now

    def slow(path: str) -> None:
        ctx.fake.now += 60

    ctx.fake.before = slow
    ctx.fetched()
    at = datetime.fromtimestamp(began, UTC)
    assert ctx.about(lambda copy, year: copy.complete_as_of(year)) == at


@pytest.mark.parametrize("nothing", [{"EndDate": None}, {"EndDate": ""}, {}, None])
def test_nothing_is_locked(ctx: Ctx, nothing: object) -> None:
    ctx.fake.locked = {"LockedPeriod": nothing}
    assert ctx.fetched()["last_till_och_med"] is None
    assert ctx.read(lambda copy: copy.locked_through()) is None


@pytest.mark.parametrize(
    "strange",
    [{}, [], {"LockedPeriod": {"EndDate": "i går"}}, {"LockedPeriod": "2026-01-31"}],
)
def test_an_answer_that_makes_no_sense_is_not_guessed(ctx: Ctx, strange: object) -> None:
    ctx.fake.locked = strange
    ctx.fetch()
    assert ctx.code == "FORTNOX_UNAVAILABLE"
    assert ctx.everything() == []


@pytest.mark.parametrize("path", ["financialyears", "voucherfileconnections"])
@pytest.mark.parametrize("content", [b"<html>", b"[]", b"{}", b'{"FinancialYears": [{}]}'])
def test_a_list_that_makes_no_sense_is_not_guessed(ctx: Ctx, path: str, content: bytes) -> None:
    strange = httpx2.Response(200, content=content)
    ctx.fake.before = lambda asked: strange if asked == path else None
    ctx.fetch()
    assert ctx.code == "FORTNOX_UNAVAILABLE"
    assert ctx.everything() == []


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (failed(400, 2000663, "Har inte behörighet för scope."), "CONSENT_REVOKED"),
        (failed(403, 2001101, "Det finns ingen aktiv licens"), "LICENSE_MISSING"),
        (httpx2.Response(503), "FORTNOX_UNAVAILABLE"),
    ],
)
@pytest.mark.parametrize("path", ["sie/4", "settings/lockedperiod", "voucherfileconnections"])
def test_an_error_from_fortnox_is_passed_on(
    ctx: Ctx, path: str, answer: httpx2.Response, code: str
) -> None:
    ctx.fake.before = lambda asked: answer if asked == path else None
    ctx.fetch()
    assert ctx.code == code
    assert ctx.everything() == []


# --- The years ---


def test_a_first_year_that_is_not_twelve_months_was_when_it_started(ctx: Ctx) -> None:
    ctx.fake.years = [
        Year(date(2024, 9, 16), date(2025, 12, 31)),
        calendar(2026),
        Year(date(2027, 1, 1), date(2027, 6, 30)),
        Year(date(2027, 7, 1), date(2028, 6, 30)),
    ]
    ctx.fetched()
    assert [year.deviation for year in ctx.years()] == [
        YearDeviation.STARTED,
        None,
        YearDeviation.CHANGED,
        None,
    ]
    assert {year.company_form for year in ctx.years()} == {CompanyForm.AB}


@pytest.mark.parametrize(
    "years",
    [
        [Year(date(2025, 1, 1), date(2026, 12, 31))],
        [calendar(2025), Year(date(2026, 1, 15), date(2026, 12, 31))],
        [calendar(2024), calendar(2026)],
        [calendar(2025), Year(date(2025, 12, 1), date(2026, 11, 30))],
        [Year(date(2026, 12, 31), date(2026, 1, 1))],
    ],
)
def test_a_year_that_the_core_refuses_stops_the_fetch(ctx: Ctx, years: list[Year]) -> None:
    ctx.fake.years = years
    ctx.fetch()
    assert ctx.code == "INVALID_YEAR"
    assert any(str(day) in ctx.message for year in years for day in (year.start, year.end))
    assert ctx.everything() == []


def test_the_form_comes_from_the_profile(bare: Ctx) -> None:
    """A sole trader has the calendar year, so the same year is refused for one."""
    broken = [Year(date(2025, 7, 1), date(2026, 6, 30))]
    bare.fake.years = broken
    trader = bare.new_company(form=CompanyForm.EF)
    trader.fetch()
    assert trader.code == "INVALID_YEAR"
    bare.new_company(form=CompanyForm.AB).fetched()
    bare.fake.years = [calendar(2026)]
    trader.fetched()
    assert trader.year().company_form == CompanyForm.EF


def test_a_company_without_a_profile_is_told_so(bare: Ctx) -> None:
    company = bare.new_company(form=None)
    company.fake.sent.clear()
    company.fetch()
    assert company.code == "PROFILE_MISSING"
    assert company.fake.to_api() == []


def test_a_company_without_years_does_not_empty_the_copy(ctx: Ctx) -> None:
    ctx.fake.years[0].vouchers.append(booked("A1"))
    ctx.fetched()
    before = ctx.everything()
    ctx.fake.years = []
    ctx.fetch()
    assert ctx.code == "NO_YEARS"
    assert ctx.everything() == before


def test_a_file_for_another_year_is_refused(ctx: Ctx) -> None:
    ctx.fake.years[0].file = calendar(2025).sie()
    ctx.fetch()
    assert ctx.code == "INVALID_FILE"
    assert "2026-01-01–2026-12-31" in ctx.message
    assert ctx.everything() == []


@pytest.mark.parametrize(
    "vouchers",
    [
        [booked("A1", on=date(2025, 12, 31))],
        [booked("A1"), booked("A1", 700)],
        [replace(booked("A1"), rows=(row(6250, 100), row(1930, -99)))],
    ],
)
def test_vouchers_that_cannot_be_right_are_refused(ctx: Ctx, vouchers: list[SieVoucher]) -> None:
    ctx.fake.years[0].vouchers = vouchers
    ctx.fetch()
    assert ctx.code == "INVALID_FILE"
    assert "A1" in ctx.message
    assert ctx.everything() == []


def test_every_account_that_does_not_add_up_is_named(ctx: Ctx) -> None:
    ctx.fake.years = [calendar(2025, in_year(2025)), calendar(2026, booked("A1"))]
    ctx.fake.years[1].closing = {6250: 49900, 1930: 0}
    ctx.fetch()
    assert ctx.code == "DOES_NOT_ADD_UP"
    assert "6250" in ctx.message and "1930" in ctx.message
    assert "1,00" in ctx.message and "-500,00" in ctx.message
    assert "2025" not in ctx.message


# --- What is saved ---


def test_a_changed_voucher_is_counted_and_its_history_kept(ctx: Ctx) -> None:
    year = ctx.fake.years[0]
    year.vouchers = [booked("A1"), booked("A2")]
    assert ctx.fetched()["nya"] == 2
    year.vouchers = [booked("A1", text="Frakt"), booked("A2"), booked("A3")]
    answer = ctx.fetched()
    assert (answer["nya"], answer["andrade"], answer["forsvunna"]) == (1, 1, [])
    history = ctx.about(lambda c, year: c.history(year, VoucherNumber("A", 1)))
    assert [voucher.description for voucher in history] == ["Porto", "Frakt"]


def test_a_year_that_is_gone_takes_its_vouchers_with_it(ctx: Ctx) -> None:
    ctx.fake.years = [calendar(2025, in_year(2025)), calendar(2026, booked("A1"))]
    ctx.fetched()
    old = ctx.year(2025)
    ctx.fake.years.pop(0)
    [gone] = ctx.fetched()["forsvunna"]
    assert (gone["nummer"], gone["rakenskapsar"]) == ("A1", "2025-12-31")
    assert ctx.read(lambda copy: copy.complete_as_of(old)) is None
    with pytest.raises(YearNotFetched):
        ctx.read(lambda copy: copy.opening_balances(old))


def test_accounts_and_attached_documents_follow(ctx: Ctx) -> None:
    year = ctx.fake.years[0]
    year.vouchers = [booked("A1"), booked("A2")]
    year.names = {1930: "Företagskonto", 6250: "Porto"}
    # Several on one voucher, and one on a voucher that is not in the file.
    year.attached = ["A2", "A2", "L99"]
    ctx.fetched()

    def attached() -> list[bool]:
        numbers = [VoucherNumber("A", 1), VoucherNumber("A", 2)]
        return [ctx.about(lambda copy, year, n=n: copy.has_attachment(year, n)) for n in numbers]

    names = {BANK: "Företagskonto", AccountNumber(6250): "Porto"}
    assert ctx.about(lambda c, year: c.accounts(year)) == names
    assert attached() == [False, True]
    year.attached = ["A1"]
    year.names = {1930: "Bank", 6250: "Porto"}
    ctx.fetched()
    assert attached() == [True, False]
    assert ctx.about(lambda c, year: c.accounts(year))[BANK] == "Bank"


def test_every_page_of_the_attached_documents_is_read(ctx: Ctx) -> None:
    year = ctx.fake.years[0]
    year.vouchers = [booked("A1201")]
    year.attached = [f"A{number}" for number in range(1, 1202)]
    ctx.fetched()
    last = VoucherNumber("A", 1201)
    assert ctx.about(lambda copy, year: copy.has_attachment(year, last))


@settings(max_examples=15, deadline=None)
@for_all(many_vouchers, opening_balances, st.booleans())
def test_the_copy_is_what_the_file_says_and_the_same_again(
    server: Server, vouchers: list[SieVoucher], opening: dict[int, int], fails: bool
) -> None:
    """The invariants of the spec: right to the öre, no change the second time or by a failure."""
    with server.db.owner.begin() as conn:
        conn.execute(text("DELETE FROM fortnox_connections"))
    fake = Books(years=[calendar(2026, *vouchers, opening=opening)])
    ctx = Ctx(new_ctx(server, fake, fake.app()), fake)
    ctx.company.profile(CompanyForm.AB, None)
    ctx.company.connect()
    assert ctx.fetched()["nya"] == len(vouchers)
    year = ctx.year()
    moved = ctx.read(lambda copy: copy.balances(year))
    assert {a.value: amount.ore for a, amount in moved.items()} == totals(vouchers)
    if opening:
        found = ctx.read(lambda copy: copy.opening_balances(year))
        assert {a.value: amount.ore for a, amount in found.items()} == opening
    before = ctx.everything()
    if fails:
        fake.years[0].vouchers = [*vouchers, booked("Q1")]
        fake.years[0].closing = {8999: 1 + totals(vouchers).get(8999, 0)}
        ctx.fetch()
        assert ctx.code == "DOES_NOT_ADD_UP"
    else:
        answer = ctx.fetched()
        assert (answer["nya"], answer["andrade"], answer["forsvunna"]) == (0, 0, [])
    assert ctx.everything() == before


# --- The login of its own ---


def test_the_tool_is_the_only_thing_that_needs_the_login(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_SYNC_URL", raising=False)
    fetch_tools.sync_engine.cache_clear()
    overrides = ctx.company.server.app.dependency_overrides
    engine = overrides.pop(fetch_tools.sync_engine)
    try:
        assert ctx.company.claude.use("vilket_bolag")["roll"] == "ansvarig"
        ctx.fetch()
        assert ctx.code == "NOT_CONFIGURED"
        assert "DATABASE_SYNC_URL" in ctx.message
    finally:
        overrides[fetch_tools.sync_engine] = engine


def test_a_login_that_sees_every_company_is_never_used(ctx: Ctx, db: Database) -> None:
    """Without row level security the fetch would change the copies of the other companies."""
    ctx.fetched()
    before = ctx.everything()
    overrides = ctx.company.server.app.dependency_overrides
    engine = overrides[fetch_tools.sync_engine]
    overrides[fetch_tools.sync_engine] = lambda: db.owner
    ctx.fake.years[0].vouchers.append(booked("A1"))
    try:
        ctx.fetch()
        assert ctx.code == "UNEXPECTED"
    finally:
        overrides[fetch_tools.sync_engine] = engine
    assert ctx.everything() == before


def test_claude_is_told_to_wait_for_emil(ctx: Ctx) -> None:
    [tool] = [tool for tool in ctx.company.claude.tools() if tool.name == TOOL]
    assert set(tool.input_schema["properties"]) == {"anrop_id"}
    assert "bett om" in (tool.description or "")
    assert ctx.company.claude.subject == EMIL
