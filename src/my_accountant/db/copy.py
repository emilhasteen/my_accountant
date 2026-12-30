"""The copy of the ledger in Fortnox. Fortnox is always right (ADR 0009)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import Connection, text

from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.rows import insert_rows, load_rows, query_all
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.ledger.voucher import VoucherRow


@dataclass(frozen=True, slots=True)
class FetchedVoucher:
    """A voucher as it stands in Fortnox. It may lack what the core requires of a draft."""

    financial_year: FinancialYear
    number: VoucherNumber
    booking_date: date
    description: str
    rows: tuple[VoucherRow, ...]

    def __post_init__(self) -> None:
        difference = sum((row.debit - row.credit for row in self.rows), Money(0))
        if difference != Money(0):
            raise ValueError(f"{self.number} från Fortnox balanserar inte: {difference} kr")


@dataclass(frozen=True, slots=True)
class YearContents:
    """What a year has in Fortnox besides its vouchers."""

    financial_year: FinancialYear
    accounts: Mapping[AccountNumber, str]
    opening_balances: Mapping[AccountNumber, Money] | None
    """Debit minus credit, or ``None`` when Fortnox gave none at all."""
    attached: frozenset[VoucherNumber]
    """The vouchers that have a source document attached in Fortnox."""


@dataclass(frozen=True, slots=True)
class Snapshot:
    """What one fetch found.

    ``financial_years`` is always every year in Fortnox. If ``complete`` is true,
    ``vouchers`` is every voucher too, and the copy drops those that are missing.
    Otherwise they are left as they are. ``contents`` is about every year, or left out.
    """

    financial_years: tuple[FinancialYear, ...]
    locked_through: date | None
    vouchers: tuple[FetchedVoucher, ...]
    fetched_at: datetime
    complete: bool
    contents: tuple[YearContents, ...] = ()

    def __post_init__(self) -> None:
        # Checked here and not when reading: a year can be shortened in Fortnox
        # while the copy still has an old version of a voucher outside it.
        for voucher in self.vouchers:
            year = voucher.financial_year
            if year not in self.financial_years:
                raise ValueError(f"räkenskapsåret för {voucher.number} saknas i hämtningen")
            if not year.start <= voucher.booking_date <= year.end:
                raise ValueError(f"{voucher.number} från Fortnox ligger utanför sitt räkenskapsår")
        seen: set[tuple[date, VoucherNumber]] = set()
        for voucher in self.vouchers:
            key = (voucher.financial_year.start, voucher.number)
            if key in seen:
                raise ValueError(f"{voucher.number} finns två gånger i hämtningen")
            seen.add(key)
        described = sorted(found.financial_year.start for found in self.contents)
        every = sorted(year.start for year in self.financial_years)
        if self.contents and not (self.complete and described == every):
            raise ValueError("innehållet ska gälla varje räkenskapsår i en fullständig hämtning")


@dataclass(frozen=True, slots=True)
class Changes:
    """What a save changed in the copy."""

    new: tuple[FetchedVoucher, ...]
    changed: tuple[FetchedVoucher, ...]
    gone: tuple[FetchedVoucher, ...]


@dataclass(frozen=True, slots=True)
class AccountRow:
    """One posting on an account."""

    booking_date: date
    text: str
    amount: Money
    """Debit minus credit."""
    number: VoucherNumber


class CopyErrorCode(StrEnum):
    YEAR_NOT_FETCHED = "YEAR_NOT_FETCHED"
    OPENING_BALANCES_MISSING = "OPENING_BALANCES_MISSING"


@dataclass(frozen=True, slots=True)
class CopyError:
    """Why the copy has no answer. ``message`` is in Swedish."""

    code: CopyErrorCode
    message: str


class _NoAnswer(ValueError):
    def __init__(self, error: CopyError) -> None:
        super().__init__(error.message)
        self.error = error


class YearNotFetched(_NoAnswer):
    """The whole year has never been fetched, so nothing is known about it."""


class OpeningBalancesMissing(_NoAnswer):
    """The year has been fetched, and Fortnox gave no opening balances for it."""


class OpeningBalances(dict[AccountNumber, Money]):
    """Account to amount. An account that has none is zero, since others have."""

    def __missing__(self, account: AccountNumber) -> Money:
        return Money(0)


class LedgerCopy:
    """The copy for the tenant of the given transaction. Only the ``sync`` role can save."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def save(self, snapshot: Snapshot) -> Changes:
        """Make the copy say what Fortnox says. Unchanged vouchers are left alone."""
        self._save_state(snapshot)
        starts = {year.start for year in snapshot.financial_years}
        new: list[FetchedVoucher] = []
        changed: list[FetchedVoucher] = []
        gone = [
            v for y in self.financial_years() if y.start not in starts for v in self.vouchers(y)
        ]
        self._conn.execute(text("UPDATE financial_years SET in_fortnox = false"))
        for year in snapshot.financial_years:
            self._save_year(year)
        for year in snapshot.financial_years:
            fetched = {v.number: v for v in snapshot.vouchers if v.financial_year == year}
            if fetched or snapshot.complete:
                current = {v.number: v for v in self.vouchers(year)}
                new += [v for number, v in fetched.items() if number not in current]
                changed += [v for n, v in fetched.items() if n in current and current[n] != v]
                if snapshot.complete:
                    gone += [v for number, v in current.items() if number not in fetched]
        self._add_versions([*new, *changed], snapshot.fetched_at)
        self._add_versions(gone, snapshot.fetched_at, removed=True)
        self._save_completeness(snapshot)
        for contents in snapshot.contents:
            self._save_contents(contents)
        return Changes(tuple(new), tuple(changed), tuple(gone))

    def financial_years(self) -> tuple[FinancialYear, ...]:
        query = text("SELECT * FROM financial_years WHERE in_fortnox ORDER BY start_date")
        return tuple(
            FinancialYear(
                row["start_date"],
                row["end_date"],
                CompanyForm(row["company_form"]),
                YearDeviation(row["deviation"]) if row["deviation"] else None,
            )
            for row in query_all(self._conn, query)
        )

    def vouchers(self, financial_year: FinancialYear) -> tuple[FetchedVoucher, ...]:
        """The current version of every voucher in the year, by series and number."""
        return self._load(financial_year, "SELECT * FROM current_vouchers WHERE year_start = :year")

    def find(self, financial_year: FinancialYear, number: VoucherNumber) -> FetchedVoucher | None:
        query = (
            "SELECT * FROM current_vouchers"
            " WHERE year_start = :year AND series = :series AND number = :number"
        )
        found = self._load(financial_year, query, series=number.series, number=number.number)
        return found[0] if found else None

    def history(
        self, financial_year: FinancialYear, number: VoucherNumber
    ) -> tuple[FetchedVoucher, ...]:
        """Every version of a voucher that has been fetched, oldest first."""
        query = (
            "SELECT * FROM vouchers"
            " WHERE NOT removed AND year_start = :year AND series = :series AND number = :number"
        )
        return self._load(financial_year, query, series=number.series, number=number.number)

    def balances(self, financial_year: FinancialYear) -> dict[AccountNumber, Money]:
        """Debit minus credit of the year's vouchers, without ``opening_balances``."""
        query = text(
            "SELECT account, sum(debit_ore)::text AS debit, sum(credit_ore)::text AS credit"
            " FROM voucher_rows r JOIN current_vouchers v ON v.id = r.voucher_id"
            " WHERE v.year_start = :year GROUP BY account ORDER BY account"
        )
        return {
            AccountNumber(row["account"]): Money(int(row["debit"]) - int(row["credit"]))
            for row in query_all(self._conn, query, year=financial_year.start)
        }

    def opening_balances(self, financial_year: FinancialYear) -> OpeningBalances:
        """Debit minus credit when the year began, or an error that says why it is not known."""
        known = query_all(
            self._conn,
            text(
                "SELECT has_opening_balances FROM financial_years"
                " WHERE in_fortnox AND complete_as_of IS NOT NULL AND start_date = :year"
            ),
            year=financial_year.start,
        )
        which = f"räkenskapsåret {financial_year.start}–{financial_year.end}"
        if not known:
            code = CopyErrorCode.YEAR_NOT_FETCHED
            raise YearNotFetched(CopyError(code, f"{which} har inte hämtats från Fortnox"))
        if not known[0]["has_opening_balances"]:
            code = CopyErrorCode.OPENING_BALANCES_MISSING
            raise OpeningBalancesMissing(
                CopyError(code, f"ingående balans saknas i Fortnox för {which}")
            )
        query = text("SELECT account, amount_ore FROM opening_balances WHERE year_start = :year")
        return OpeningBalances(
            (AccountNumber(row["account"]), Money(row["amount_ore"]))
            for row in query_all(self._conn, query, year=financial_year.start)
        )

    def account_rows(
        self, financial_year: FinancialYear, account: AccountNumber, start: date, end: date
    ) -> tuple[AccountRow, ...]:
        """The postings on an account, from ``start`` through ``end``, by day and number.

        Days after ``complete_as_of`` are not known, which is not the same as empty.
        """
        query = text(
            "SELECT v.booking_date, v.series, v.number, r.debit_ore - r.credit_ore AS amount,"
            " CASE WHEN trim(r.text) <> '' THEN r.text ELSE v.description END AS text"
            " FROM voucher_rows r JOIN current_vouchers v ON v.id = r.voucher_id"
            " WHERE v.year_start = :year AND r.account = :account"
            " AND v.booking_date BETWEEN :start AND :end"
            ' ORDER BY v.booking_date, v.series COLLATE "C", v.number, r.position'
        )
        found = query_all(
            self._conn,
            query,
            year=financial_year.start,
            account=account.value,
            start=start,
            end=end,
        )
        return tuple(
            AccountRow(
                row["booking_date"],
                row["text"],
                Money(row["amount"]),
                VoucherNumber(row["series"], row["number"]),
            )
            for row in found
        )

    def complete_as_of(self, financial_year: FinancialYear) -> datetime | None:
        """When the whole year was last fetched. What is booked later is not known."""
        query = text("SELECT complete_as_of FROM financial_years WHERE start_date = :year")
        return self._conn.execute(query, {"year": financial_year.start}).scalar()

    def accounts(self, financial_year: FinancialYear) -> dict[AccountNumber, str]:
        """The accounts of the year and their names."""
        query = text("SELECT account, name FROM accounts WHERE year_start = :year ORDER BY account")
        return {
            AccountNumber(row["account"]): row["name"]
            for row in query_all(self._conn, query, year=financial_year.start)
        }

    def has_attachment(self, financial_year: FinancialYear, number: VoucherNumber) -> bool:
        """Whether a source document is attached to the voucher in Fortnox."""
        query = text(
            "SELECT FROM attached_vouchers"
            " WHERE year_start = :year AND series = :series AND number = :number"
        )
        params = {"year": financial_year.start, "series": number.series, "number": number.number}
        return self._conn.execute(query, params).first() is not None

    def locked_through(self) -> date | None:
        """The last day that is locked in Fortnox."""
        return self._conn.execute(text("SELECT locked_through FROM ledger_state")).scalar()

    def last_fetched_at(self) -> datetime | None:
        return self._conn.execute(text("SELECT fetched_at FROM ledger_state")).scalar()

    def _save_state(self, snapshot: Snapshot) -> None:
        self._conn.execute(
            text(
                "INSERT INTO ledger_state (fetched_at, locked_through) VALUES (:at, :locked)"
                " ON CONFLICT (tenant_id) DO UPDATE"
                " SET fetched_at = excluded.fetched_at, locked_through = excluded.locked_through"
            ),
            {"at": snapshot.fetched_at, "locked": snapshot.locked_through},
        )

    def _save_year(self, year: FinancialYear) -> None:
        self._conn.execute(
            text(
                "INSERT INTO financial_years (start_date, end_date, company_form, deviation)"
                " VALUES (:start, :end, :form, :deviation)"
                " ON CONFLICT (tenant_id, start_date) DO UPDATE SET end_date = excluded.end_date,"
                " company_form = excluded.company_form, deviation = excluded.deviation,"
                " in_fortnox = true"
            ),
            {
                "start": year.start,
                "end": year.end,
                "form": year.company_form,
                "deviation": year.deviation,
            },
        )

    def _save_completeness(self, snapshot: Snapshot) -> None:
        """A year that is gone is not known any more, also if it should come back."""
        self._conn.execute(
            text("UPDATE financial_years SET complete_as_of = NULL WHERE NOT in_fortnox")
        )
        if snapshot.complete:
            self._conn.execute(
                text(
                    "UPDATE financial_years"
                    " SET complete_as_of = :at, has_opening_balances = false WHERE in_fortnox"
                ),
                {"at": snapshot.fetched_at},
            )

    def _save_contents(self, contents: YearContents) -> None:
        """Replace what is known about the year besides its vouchers."""
        year = contents.financial_year.start
        self._replace(
            "accounts",
            year,
            ({"account": a.value, "name": name} for a, name in contents.accounts.items()),
        )
        balances = contents.opening_balances
        self._replace(
            "opening_balances",
            year,
            ({"account": a.value, "amount_ore": m.ore} for a, m in (balances or {}).items()),
        )
        self._replace(
            "attached_vouchers",
            year,
            ({"series": number.series, "number": number.number} for number in contents.attached),
        )
        self._conn.execute(
            text("UPDATE financial_years SET has_opening_balances = :has WHERE start_date = :year"),
            {"has": balances is not None, "year": year},
        )

    def _replace(self, table: str, year: date, rows: Iterable[Mapping[str, object]]) -> None:
        self._conn.execute(text(f"DELETE FROM {table} WHERE year_start = :year"), {"year": year})
        values = [{"year_start": year, **row} for row in rows]
        if values:
            columns = ", ".join(values[0])
            placeholders = ", ".join(f":{name}" for name in values[0])
            self._conn.execute(
                text(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})"), values
            )

    def _add_versions(
        self, vouchers: Sequence[FetchedVoucher], fetched_at: datetime, removed: bool = False
    ) -> None:
        """Add what is now true of each voucher as its newest version."""
        added = {uuid4(): voucher for voucher in vouchers}
        if not added:
            return
        self._conn.execute(
            text(
                "INSERT INTO vouchers (id, year_start, series, number, version, booking_date,"
                " description, fetched_at, removed)"
                " SELECT :id, :year, :series, :number, coalesce(max(version), 0) + 1,"
                " :booking_date, :description, :fetched_at, :removed"
                " FROM vouchers"
                " WHERE year_start = :year AND series = :series AND number = :number"
            ),
            [
                {
                    "id": voucher_id,
                    "year": voucher.financial_year.start,
                    "series": voucher.number.series,
                    "number": voucher.number.number,
                    "booking_date": voucher.booking_date,
                    "description": voucher.description,
                    "fetched_at": fetched_at,
                    "removed": removed,
                }
                for voucher_id, voucher in added.items()
            ],
        )
        insert_rows(self._conn, "voucher_rows", {i: v.rows for i, v in added.items()})

    def _load(
        self, year: FinancialYear, query: str, **params: object
    ) -> tuple[FetchedVoucher, ...]:
        ordered = text(f'{query} ORDER BY series COLLATE "C", number, version')
        found = query_all(self._conn, ordered, year=year.start, **params)
        rows = load_rows(self._conn, "voucher_rows", [row["id"] for row in found])
        return tuple(
            FetchedVoucher(
                financial_year=year,
                number=VoucherNumber(row["series"], row["number"]),
                booking_date=row["booking_date"],
                description=row["description"],
                rows=rows.get(row["id"], ()),
            )
            for row in found
        )
