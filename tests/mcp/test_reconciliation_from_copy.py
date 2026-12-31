"""Tests through the MCP server for reconciling against the copy of Fortnox, for
specs/minne/avstamning-ur-kopian.md.

``visa_avstamning`` says ``bokforingen_hamtad`` when the copy is used, and
``ingaende_balans`` only when the opening balance is not from Fortnox.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

import pytest
from conftest import EMIL, Claude, Database, Login, Server, ToolFailed, running

from my_accountant.api.access import Role
from my_accountant.db.copy import FetchedVoucher, LedgerCopy, Snapshot, YearContents
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.session import tenant_session
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear
from my_accountant.ledger.voucher import VoucherRow
from my_accountant.mcp import calendar_tools

START = "2027-01-01"
Y2027 = FinancialYear(date(2027, 1, 1), date(2027, 12, 31), CompanyForm.AB)
BANK, DEBTS, RENT = AccountNumber(1930), AccountNumber(2440), AccountNumber(5010)
ZERO, RENT_PAID = Money(0), Money(25_000)
FACTS: dict[str, object] = {
    "bolagsform": "aktiebolag",
    "organisationsnummer": "556000-0001",
    "rakenskapsarets_sista_manad": 12,
    "bokforingsmetod": "faktureringsmetoden",
    "momsperiod": "kvartal",
    "senarelaggning": "månad",
    "nettoomsattning": "900 000,00",
    "arbetsgivare": False,
    "preliminarskatt": False,
    "eu_handel": False,
    "over_40_mnkr": False,
}


@pytest.fixture(scope="module")
def server(db: Database, login_service: Login) -> Iterator[Server]:
    with running(db, login_service) as server:
        at = datetime(2027, 2, 10, 12, tzinfo=UTC)
        server.app.dependency_overrides[calendar_tools.now] = lambda: at
        yield server


@pytest.fixture
def tenant(server: Server) -> UUID:
    tenant = server.db.new_tenant()
    server.role(tenant, EMIL, Role.MANAGER)
    return tenant


@pytest.fixture
def claude(server: Server, tenant: UUID) -> Claude:
    claude = Claude(server, tenant)
    fixed = {"bolagsform", "organisationsnummer"}
    values = [
        {"uppgift": name, "varde": value} | ({} if name in fixed else {"fran": START})
        for name, value in FACTS.items()
    ]
    proposal = claude.change("foresla_bolagsuppgifter", uppgifter=values, anledning="Test")
    claude.change("godkann_bolagsuppgifter", forslag=proposal["forslag"])
    for kind, account in (("bank", "1930"), ("leverantörsreskontra", "2440")):
        claude.change(
            "satt_avstamningskonto",
            typ=kind,
            namn=kind,
            konton=[account],
            intervall="månad",
            fran=START,
        )
    return claude


def fetch(db: Database, tenant: UUID, opening: dict[AccountNumber, Money] | None) -> None:
    rows = (VoucherRow(RENT, RENT_PAID, ZERO), VoucherRow(BANK, ZERO, RENT_PAID))
    rent = FetchedVoucher(Y2027, VoucherNumber("A", 1), date(2027, 1, 19), "Hyra", rows)
    contents = (YearContents(Y2027, {}, opening, frozenset()),)
    at = datetime(2027, 2, 5, 12, tzinfo=UTC)
    with tenant_session(db.sync, tenant) as conn:
        LedgerCopy(conn).save(Snapshot((Y2027,), None, (rent,), at, True, contents))


def statement(source: str = "bank", rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    paid = {"datum": "2027-01-20", "text": "HYRA", "belopp": "-250,00"}
    return {
        "konto": "1930",
        "kalla": source,
        "fran": START,
        "till": "2027-01-31",
        "ingaende": "1 000,00",
        "utgaende": "750,00",
        "rader": rows or [paid],
        "valuta": "SEK",
        "filnamn": "januari.pdf",
    }


def test_the_statement_and_the_subledger_are_enough(
    server: Server, tenant: UUID, claude: Claude
) -> None:
    fetch(server.db, tenant, {BANK: Money(100_000), DEBTS: Money(-300_000)})
    claude.change("lagg_in_kontoutdrag", **statement())
    claude.change(
        "lagg_in_reskontra",
        typ="leverantörsreskontra",
        per_datum="2027-01-31",
        summa="3 000,00",
        rader=[{"motpart": "Motpart", "faktura": "1", "kvar": "3 000,00"}],
        filnamn="lev.xlsx",
    )
    bank, debts = claude.use("visa_avstamning", period="2027-01")["rader"]
    assert (bank["saldo"], bank["bokfort"], bank["avvikelse"]) == ("750,00", "750,00", "0,00")
    assert (debts["bokfort"], debts["avvikelse"]) == ("3 000,00", "0,00")
    for shown in (bank, debts):
        assert shown["status"] == "stämmer"
        assert shown["bokforingen_hamtad"] == "2027-02-05T13:00:00+01:00"
        assert "ingaende_balans" not in shown


def test_an_opening_balance_that_is_not_from_fortnox_is_told(
    server: Server, tenant: UUID, claude: Claude
) -> None:
    fetch(server.db, tenant, None)
    claude.change("lagg_in_kontoutdrag", **statement())
    [bank] = claude.use("visa_avstamning", period="2027-01", konto="1930")["rader"]
    assert (bank["bokfort"], bank["avvikelse"]) == ("-250,00", "1 000,00")
    assert "noll" in bank["ingaende_balans"]


def test_the_ledger_as_a_file_is_refused_when_it_is_fetched(
    server: Server, tenant: UUID, claude: Claude
) -> None:
    fetch(server.db, tenant, {BANK: Money(100_000)})
    with pytest.raises(ToolFailed) as caught:
        claude.change("lagg_in_kontoutdrag", **statement("bokföring"))
    [error] = caught.value.problem["errors"]
    assert error["code"] == "ALREADY_FETCHED"
    assert "2027-02-05" in error["message"]


def test_a_company_that_has_not_been_fetched_is_as_before(claude: Claude) -> None:
    claude.change("lagg_in_kontoutdrag", **statement())
    claude.change("lagg_in_kontoutdrag", **statement("bokföring"))
    [bank] = claude.use("visa_avstamning", period="2027-01", konto="1930")["rader"]
    assert bank["status"] == "stämmer"
    assert "bokforingen_hamtad" not in bank
