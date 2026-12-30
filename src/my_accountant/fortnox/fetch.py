"""Fetches the books of a company from Fortnox to the copy (ADR 0009, ADR 0018).

Only when the user asks for it. Everything is read and checked before anything is saved, and
it is saved in one transaction, so a fetch that fails leaves the copy as it was.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import Connection, Engine, text

from my_accountant.db.copy import Changes, FetchedVoucher, LedgerCopy, Snapshot, YearContents
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.session import tenant_session
from my_accountant.fortnox import FortnoxError, unavailable
from my_accountant.fortnox.client import Answer, FortnoxClient
from my_accountant.fortnox.connection import Fortnox
from my_accountant.fortnox.sie_reader import InvalidSie, SieFile, read_sie
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.periods import AccountingPeriods, FinancialYear, YearDeviation
from my_accountant.memory.profile import ProfileStore

_PAGE = 500
"""The most that Fortnox gives at a time."""
_MAX_NAMED = 10


class PowerfulLogin(RuntimeError):
    """The login of the fetch sees every company, so it could change the wrong copy."""


@dataclass(frozen=True, slots=True)
class Fetched:
    snapshot: Snapshot
    changes: Changes


def fetch(conn: Connection, sync: Engine, fortnox: Fortnox, tenant_id: UUID) -> Fetched:
    """Fetch everything for the company of the transaction, and say what changed.

    ``conn`` belongs to the request and only reads. It also holds the lock that keeps another
    fetch away until it ends. ``sync`` logs in with the role ``sync``, which can save.
    """
    _keep_others_away(conn)
    client = fortnox.connected_client(conn)
    profile = ProfileStore(conn).current()
    if profile is None:
        raise FortnoxError(
            409,
            "PROFILE_MISSING",
            "bolagets uppgifter saknas, och bolagsformen behövs för räkenskapsåren. Lägg in dem"
            " med foresla_bolagsuppgifter först",
        )
    snapshot = read_books(client, profile.company_form, fortnox.now())
    with tenant_session(sync, tenant_id) as saving:
        _refuse_powerful_login(saving)
        return Fetched(snapshot, LedgerCopy(saving).save(snapshot))


def read_books(client: FortnoxClient, form: CompanyForm, now: datetime) -> Snapshot:
    """Everything that is booked. ``now`` is before the reading: later entries may be missing."""
    vouchers: list[FetchedVoucher] = []
    contents: list[YearContents] = []
    years = _years(client, form)
    for year_id, year in years:
        file = _file(client, year_id, year)
        try:
            vouchers += [
                FetchedVoucher(year, v.number, v.booking_date, v.description, v.rows)
                for v in file.vouchers
            ]
        except ValueError as err:
            raise _invalid_file(year, err) from err
        attached = frozenset(_attached(client, year_id))
        contents.append(YearContents(year, file.accounts, file.opening_balances, attached))
    locked_through = _locked_through(client)
    every = tuple(year for _, year in years)
    try:
        return Snapshot(every, locked_through, tuple(vouchers), now, True, tuple(contents))
    except ValueError as err:
        raise FortnoxError(502, "INVALID_FILE", f"{err}. Inget är sparat") from err


def _keep_others_away(conn: Connection) -> None:
    # Held until the transaction of the request ends, also if the application stops.
    query = text(
        "SELECT pg_try_advisory_xact_lock("
        "hashtextextended('fetch ' || current_setting('app.tenant_id'), 0))"
    )
    if not conn.execute(query).scalar_one():
        raise FortnoxError(
            409, "FETCH_RUNNING", "en hämtning pågår redan för bolaget. Vänta tills den är klar"
        )


def _refuse_powerful_login(conn: Connection) -> None:
    query = text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
    if conn.execute(query).scalar_one():
        raise PowerfulLogin("DATABASE_SYNC_URL ska logga in med rollen sync")


# --- The years ---


def _years(client: FortnoxClient, form: CompanyForm) -> list[tuple[int, FinancialYear]]:
    """Every financial year with its id in Fortnox, oldest first."""
    try:
        listed = sorted(
            (date.fromisoformat(y["FromDate"]), date.fromisoformat(y["ToDate"]), int(y["Id"]))
            for y in _list(client, "financialyears", "FinancialYears")
        )
    except (ValueError, TypeError, KeyError):
        raise unavailable() from None
    if not listed:
        raise FortnoxError(
            409, "NO_YEARS", "det finns inget räkenskapsår i Fortnox. Inget är ändrat"
        )
    try:
        years = [
            (year_id, _year(start, end, form, first=place == 0))
            for place, (start, end, year_id) in enumerate(listed)
        ]
        AccountingPeriods([year for _, year in years])  # Each follows on the one before.
    except ValueError as err:
        raise FortnoxError(
            409, "INVALID_YEAR", f"{err}. Inget är sparat. Rätta räkenskapsåret i Fortnox"
        ) from err
    return years


def _year(start: date, end: date, form: CompanyForm, *, first: bool) -> FinancialYear:
    try:
        return FinancialYear(start, end, form)
    except ValueError:
        # Not twelve months (BFL 3 kap. 3 §), or something that the core never accepts.
        deviation = YearDeviation.STARTED if first else YearDeviation.CHANGED
        return FinancialYear(start, end, form, deviation)


# --- What is in a year ---


def _file(client: FortnoxClient, year_id: int, year: FinancialYear) -> SieFile:
    """The SIE file of the year, which adds up."""
    try:
        file = read_sie(client.get("sie/4", {"financialyear": year_id}).content)
        if (file.start, file.end) != (year.start, year.end):
            raise InvalidSie(f"filen gäller {file.start}–{file.end}")
    except InvalidSie as err:
        raise _invalid_file(year, err) from err
    differences = file.differences()
    if differences:
        named = ", ".join(f"konto {a.value} skiljer {m} kr" for a, m in differences[:_MAX_NAMED])
        more = len(differences) - _MAX_NAMED
        raise FortnoxError(
            502,
            "DOES_NOT_ADD_UP",
            f"filen från Fortnox för räkenskapsåret {year.start}–{year.end} går inte ihop: {named}"
            f"{f' och {more} konton till' if more > 0 else ''}. Inget är sparat",
        )
    return file


def _attached(client: FortnoxClient, year_id: int) -> Iterator[VoucherNumber]:
    """The vouchers that have a source document."""
    files = _list(client, "voucherfileconnections", "VoucherFileConnections", year_id)
    try:
        for found in files:
            yield VoucherNumber(str(found["VoucherSeries"]), int(found["VoucherNumber"]))
    except (ValueError, TypeError, KeyError):
        raise unavailable() from None


def _invalid_file(year: FinancialYear, reason: ValueError) -> FortnoxError:
    return FortnoxError(
        502,
        "INVALID_FILE",
        f"filen från Fortnox för räkenskapsåret {year.start}–{year.end} går inte att läsa:"
        f" {reason}. Inget är sparat",
    )


# --- The rest ---


def _locked_through(client: FortnoxClient) -> date | None:
    """The last day that is locked. Without a day nothing is, according to Fortnox."""
    try:
        period = _json(client.get("settings/lockedperiod"))["LockedPeriod"]
        day = None if period is None else period.get("EndDate")
        return date.fromisoformat(day) if day else None
    except (ValueError, TypeError, KeyError, AttributeError):
        raise unavailable() from None


def _list(
    client: FortnoxClient, path: str, name: str, year_id: int | None = None
) -> list[dict[str, Any]]:
    """Every page of a list."""
    found: list[dict[str, Any]] = []
    params = {"limit": _PAGE} | ({} if year_id is None else {"financialyear": year_id})
    page = 1
    while True:
        answer = _json(client.get(path, params | {"page": page}))
        try:
            rows: object = answer[name]
            about = answer.get("MetaInformation")
            pages = int(about["@TotalPages"]) if about else None
        except (ValueError, TypeError, KeyError):
            raise unavailable() from None
        if not isinstance(rows, list):
            raise unavailable()
        found += cast("Sequence[dict[str, Any]]", rows)
        # Not every description of the API says that the number of pages is in the answer.
        if page >= pages if pages is not None else len(found) < page * _PAGE:
            return found
        page += 1


def _json(answer: Answer) -> dict[str, Any]:
    try:
        found: object = answer.json()
    except ValueError:
        raise unavailable() from None
    if not isinstance(found, dict):
        raise unavailable()
    return cast("dict[str, Any]", found)
