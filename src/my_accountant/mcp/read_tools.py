"""Questions about the books for Claude, answered from the copy of Fortnox.

The endpoints below ``/api/bokforing`` read and add up, and the tools pass on to
them. What is approved but not yet fetched back from Fortnox is always kept apart.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any, NoReturn
from zoneinfo import ZoneInfo

from fastapi import Depends, Query
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from pydantic import BaseModel, Field
from sqlalchemy import Connection

from my_accountant.api.access import tenant_connection, tenant_router
from my_accountant.api.errors import ApiError
from my_accountant.db.copy import FetchedVoucher, LedgerCopy
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.outbox import Outbox
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear
from my_accountant.ledger.voucher import Voucher as ApprovedVoucher
from my_accountant.ledger.voucher import VoucherRow
from my_accountant.mcp.case_tools import Account, Amount, Voucher, Year
from my_accountant.mcp.server import READS, call_api

MAX_POSTS = 20
MAX_HITS = 20
_SWEDEN = ZoneInfo("Europe/Stockholm")
_ZERO = Money(0)

# A year, or its last day where two years end in the same calendar year.
YearRef = Year | date

# --- The copy, as the answers see it ---


class _Books:
    """What has been fetched for the company. There are no answers before that."""

    def __init__(self, conn: Connection) -> None:
        self.copy = LedgerCopy(conn)
        fetched_at = self.copy.last_fetched_at()
        if fetched_at is None:
            raise ApiError(
                409, "NOT_FETCHED", "bokföringen har inte hämtats från Fortnox än, så svar saknas"
            )
        self.fetched_at = fetched_at.astimezone(_SWEDEN).isoformat(timespec="seconds")
        self.years = self.copy.financial_years()
        self.waiting = tuple(entry.voucher for entry in Outbox(conn).pending())

    def name(self, year: FinancialYear) -> int | str:
        """The calendar year the financial year ends in, if that says which one it is."""
        shared = sum(other.end.year == year.end.year for other in self.years) > 1
        return year.end.isoformat() if shared else year.end.year

    def year(self, asked: int | date | None) -> FinancialYear:
        """The year that was asked for, or else the latest one that has begun."""
        if asked is None:
            today = datetime.now(_SWEDEN).date()
            found = [year for year in self.years if year.start <= today][-1:]
        elif isinstance(asked, date):
            found = [year for year in self.years if year.end == asked]
        else:
            found = [year for year in self.years if year.end.year == asked]
        if len(found) > 1:
            ends = " och ".join(year.end.isoformat() for year in found)
            raise ApiError(
                422,
                "AMBIGUOUS_YEAR",
                f"räkenskapsåren som slutar {ends} slutar samma kalenderår, ange slutdagen",
            )
        if not found:
            years = ", ".join(str(self.name(year)) for year in self.years)
            raise ApiError(
                422, "UNKNOWN_YEAR", f"räkenskapsåret finns inte, de som finns är: {years}"
            )
        return found[0]


def _in_year(day: date, year: FinancialYear) -> bool:
    return year.start <= day <= year.end


# --- Balances ---


@dataclass(frozen=True, slots=True)
class _Interval:
    """One account or several in a row, with the text that asked for it."""

    asked: str
    first: AccountNumber
    last: AccountNumber

    @classmethod
    def parse(cls, asked: str) -> _Interval:
        first, dash, last = asked.partition("-")
        try:
            interval = cls(
                asked, AccountNumber.parse(first), AccountNumber.parse(last if dash else first)
            )
        except ValueError as err:
            raise ApiError(
                422, "INVALID_REQUEST", "ett konto är fyra siffror, och ett intervall 5000-5999"
            ) from err
        if interval.last.value < interval.first.value:
            raise ApiError(422, "INVALID_REQUEST", f"intervallet {asked} är baklänges")
        if interval.first.is_balance_sheet() != interval.last.is_balance_sheet():
            raise ApiError(
                422,
                "MIXED_ACCOUNTS",
                f"{asked} har både balanskonton och resultatkonton, fråga om dem var för sig",
            )
        return interval

    def holds(self, row: VoucherRow) -> bool:
        return self.first.value <= row.account.value <= self.last.value


def _sums(
    interval: _Interval, vouchers: Iterable[FetchedVoucher | ApprovedVoucher]
) -> tuple[Money, Money, int]:
    """Debit, credit and number of vouchers with a row in the interval."""
    per_voucher = [[row for row in v.rows if interval.holds(row)] for v in vouchers]
    rows = [row for found in per_voucher for row in found]
    return (
        sum((row.debit for row in rows), _ZERO),
        sum((row.credit for row in rows), _ZERO),
        sum(bool(found) for found in per_voucher),
    )


def _post(
    interval: _Interval,
    booked: Sequence[FetchedVoucher],
    waiting: Sequence[ApprovedVoucher],
) -> dict[str, Any]:
    debit, credit, count = _sums(interval, booked)
    post: dict[str, Any] = {
        "konton": interval.asked,
        "debet": str(debit),
        "kredit": str(credit),
        "antal_verifikationer": count,
    }
    if interval.first.is_balance_sheet():
        # The copy has no opening balances, so this is not a balance.
        post |= {"forandring": str(debit - credit), "ingaende_balans": "saknas"}
    else:
        post["saldo"] = str(debit - credit)
    debit, credit, count = _sums(interval, waiting)
    post["pa_vag_till_fortnox"] = {
        "debet": str(debit),
        "kredit": str(credit),
        "belopp": str(debit - credit),
        "antal_verifikationer": count,
    }
    return post


# --- Search ---


class BalanceQuery(BaseModel):
    accounts: list[str] = Field(alias="konton", min_length=1, max_length=MAX_POSTS)
    year: YearRef | None = Field(None, alias="rakenskapsar")
    until: date | None = Field(None, alias="till_och_med")


class SearchQuery(BaseModel):
    """Only what matches everything that is given."""

    words: str = Field("", alias="text")
    account: Account | None = Field(None, alias="konto")
    amount: Amount | None = Field(None, alias="belopp")
    since: date | None = Field(None, alias="fran")
    until: date | None = Field(None, alias="till")
    year: YearRef | None = Field(None, alias="rakenskapsar")

    def is_empty(self) -> bool:
        others = (self.account, self.amount, self.since, self.until, self.year)
        return not self.words.strip() and all(value is None for value in others)

    def matches(self, voucher: FetchedVoucher | ApprovedVoucher) -> bool:
        """Everything but the year. Account and amount must be on the same row."""
        if self.since and voucher.booking_date < self.since:
            return False
        if self.until and voucher.booking_date > self.until:
            return False
        texts = [voucher.description, *(row.text or "" for row in voucher.rows)]
        said = "\n".join(texts).casefold()
        if not all(word in said for word in self.words.casefold().split()):
            return False
        if self.account is None and self.amount is None:
            return True
        return any(
            (self.account is None or row.account == self.account)
            and (self.amount is None or _has_amount(row, self.amount))
            for row in voucher.rows
        )


def _has_amount(row: VoucherRow, amount: Money) -> bool:
    """Zero is only the amount of a row that has nothing on either side."""
    return amount in (row.debit, row.credit) and (amount != _ZERO or row.debit == row.credit)


class VoucherQuery(BaseModel):
    number: Voucher = Field(alias="nummer")
    year: YearRef | None = Field(None, alias="rakenskapsar")


# --- Endpoints ---

router = tenant_router("/api/bokforing")

Transaction = Annotated[Connection, Depends(tenant_connection)]


@router.get("/saldo")
def show_balance(query: Annotated[BalanceQuery, Query()], conn: Transaction) -> dict[str, Any]:
    books = _Books(conn)
    intervals = [_Interval.parse(asked) for asked in query.accounts]
    year = books.year(query.year)
    until = query.until or year.end
    if not _in_year(until, year):
        raise ApiError(
            422,
            "DATE_OUTSIDE_YEAR",
            f"{until} ligger utanför räkenskapsåret {year.start}–{year.end}",
        )
    booked = [v for v in books.copy.vouchers(year) if v.booking_date <= until]
    waiting = [v for v in books.waiting if year.start <= v.booking_date <= until]
    return {
        "rakenskapsar": books.name(year),
        "hamtat": books.fetched_at,
        "poster": [_post(interval, booked, waiting) for interval in intervals],
    }


@router.get("/verifikationer")
def search_vouchers(query: Annotated[SearchQuery, Query()], conn: Transaction) -> dict[str, Any]:
    books = _Books(conn)
    if query.is_empty():
        raise ApiError(422, "INVALID_REQUEST", "ange minst en uppgift att söka på")
    years = books.years if query.year is None else (books.year(query.year),)
    waiting = [
        (v, year)
        for v in books.waiting
        for year in years
        if _in_year(v.booking_date, year) and query.matches(v)
    ]
    hits = [v for year in years for v in books.copy.vouchers(year) if query.matches(v)]
    hits.sort(key=lambda v: (v.booking_date, v.financial_year.start, v.number), reverse=True)
    waiting.sort(key=lambda found: found[0].booking_date, reverse=True)
    return {
        "rakenskapsar": "alla" if query.year is None else books.name(years[0]),
        "hamtat": books.fetched_at,
        "antal": len(hits),
        "traffar": [
            {
                "nummer": str(v.number),
                "rakenskapsar": books.name(v.financial_year),
                "bokforingsdag": v.booking_date.isoformat(),
                "beskrivning": v.description,
            }
            for v in hits[:MAX_HITS]
        ],
        "pa_vag_till_fortnox": [
            {
                "rakenskapsar": books.name(year),
                "bokforingsdag": v.booking_date.isoformat(),
                "beskrivning": v.description,
            }
            for v, year in waiting
        ],
    }


@router.get("/verifikation")
def show_voucher(query: Annotated[VoucherQuery, Query()], conn: Transaction) -> dict[str, Any]:
    books = _Books(conn)
    year = books.year(query.year)
    voucher = books.copy.find(year, query.number)
    if voucher is None:
        _missing(books, year, query.number)
    return {
        "nummer": str(voucher.number),
        "rakenskapsar": books.name(year),
        "hamtat": books.fetched_at,
        "bokforingsdag": voucher.booking_date.isoformat(),
        "beskrivning": voucher.description,
        "underlag": "kontrollera i Fortnox",
        "rader": [
            {
                "konto": str(row.account.value),
                "debet": str(row.debit),
                "kredit": str(row.credit),
                "text": row.text,
            }
            for row in voucher.rows
        ],
    }


def _missing(books: _Books, year: FinancialYear, number: VoucherNumber) -> NoReturn:
    """Raise what says why the year has no such voucher."""
    where = f"{number} i räkenskapsåret {books.name(year)}"
    if books.copy.history(year, number):
        raise ApiError(410, "REMOVED_IN_FORTNOX", f"{where} har försvunnit ur Fortnox")
    raise ApiError(404, "NOT_FOUND", f"{where} finns inte")


# --- Tools ---


def register(server: MCPServer) -> None:
    """Add the tools that read the books."""
    server.add_tool(show_balance_tool, name="visa_saldo", annotations=READS)
    server.add_tool(search_vouchers_tool, name="sok_verifikationer", annotations=READS)
    server.add_tool(show_voucher_tool, name="visa_verifikation", annotations=READS)


def _given(**values: object) -> dict[str, str | int | list[str]]:
    """The values as query parameters, without those that were left out."""
    return {
        name: value if isinstance(value, (int, list)) else str(value)
        for name, value in values.items()
        if value is not None
    }


async def show_balance_tool(
    ctx: Context,
    konton: Annotated[
        list[str],
        Field(
            min_length=1,
            max_length=MAX_POSTS,
            description="Konton eller intervall, t.ex. 1930 eller 5000-5999.",
        ),
    ],
    rakenskapsar: YearRef | None = None,
    till_och_med: date | None = None,
) -> dict[str, Any]:
    """Vad som är bokfört på konton, enligt kopian av Fortnox.

    Räkna aldrig ihop belopp själv: fråga efter ett intervall. Beloppen är debet minus
    kredit. Resultatkonton (klass 3–8) har saldo. Balanskonton (klass 1–2) har bara
    forandring under året, eftersom ingående balanser saknas: kalla det aldrig saldo.
    Får ett konto 0,00 och noll verifikationer kan kontonumret vara fel.
    Det som står i pa_vag_till_fortnox är godkänt men inte med i beloppet.
    hamtat säger när uppgifterna hämtades från Fortnox. Utan rakenskapsar gäller det
    senaste räkenskapsåret som har börjat. Ärenden om en verifikation finns med
    sok_arenden.
    """
    params = _given(konton=konton, rakenskapsar=rakenskapsar, till_och_med=till_och_med)
    return await call_api(ctx, "GET", "/bokforing/saldo", params=params)


async def search_vouchers_tool(
    ctx: Context,
    text: Annotated[
        str | None, Field(description="Ord i beskrivningen eller radernas text. Alla ska finnas.")
    ] = None,
    konto: Account | None = None,
    belopp: Annotated[
        Amount | None,
        Field(description="Exakt debet eller kredit på en rad, på samma rad som konto."),
    ] = None,
    fran: date | None = None,
    till: date | None = None,
    rakenskapsar: YearRef | None = None,
) -> dict[str, Any]:
    """Hitta verifikationer i kopian av Fortnox. Ange minst en uppgift.

    Allt som anges ska stämma. De senaste bokföringsdagarna kommer först, högst 20
    träffar, och antal säger hur många som finns. Utan rakenskapsar söks alla år.
    Det som står i pa_vag_till_fortnox är godkänt men inte bokfört i kopian än.
    Räkna aldrig ihop belopp själv: fråga visa_saldo efter ett intervall.
    Ärenden om en verifikation finns med sok_arenden.
    """
    params = _given(
        text=text,
        konto=None if konto is None else konto.value,
        belopp=belopp,
        fran=fran,
        till=till,
        rakenskapsar=rakenskapsar,
    )
    return await call_api(ctx, "GET", "/bokforing/verifikationer", params=params)


async def show_voucher_tool(
    ctx: Context,
    nummer: Annotated[Voucher, Field(description="Serie och nummer i Fortnox, t.ex. A12.")],
    rakenskapsar: YearRef | None = None,
) -> dict[str, Any]:
    """Visa en verifikation med bokföringsdag, beskrivning och alla rader.

    Verktyget vet inte om ett underlag är bifogat: säg aldrig att underlaget finns
    eller saknas, utan be användaren kontrollera i Fortnox. Utan rakenskapsar gäller
    det senaste räkenskapsåret som har börjat. Ärenden om verifikationen finns med
    sok_arenden.
    """
    params = _given(nummer=nummer, rakenskapsar=rakenskapsar)
    return await call_api(ctx, "GET", "/bokforing/verifikation", params=params)
