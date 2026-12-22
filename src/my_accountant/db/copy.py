"""The copy of the ledger in Fortnox. Fortnox is always right (ADR 0009)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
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
class Snapshot:
    """What one fetch found.

    ``financial_years`` is always every year in Fortnox. If ``complete`` is true,
    ``vouchers`` is every voucher too, and the copy drops those that are missing.
    Otherwise they are left as they are.
    """

    financial_years: tuple[FinancialYear, ...]
    locked_through: date | None
    vouchers: tuple[FetchedVoucher, ...]
    fetched_at: datetime
    complete: bool

    def __post_init__(self) -> None:
        # Checked here and not when reading: a year can be shortened in Fortnox
        # while the copy still has an old version of a voucher outside it.
        for voucher in self.vouchers:
            year = voucher.financial_year
            if year not in self.financial_years:
                raise ValueError(f"räkenskapsåret för {voucher.number} saknas i hämtningen")
            if not year.start <= voucher.booking_date <= year.end:
                raise ValueError(f"{voucher.number} från Fortnox ligger utanför sitt räkenskapsår")
        if len({(v.financial_year.start, v.number) for v in self.vouchers}) < len(self.vouchers):
            raise ValueError("samma verifikation finns två gånger i hämtningen")


class LedgerCopy:
    """The copy for the tenant of the given transaction. Only the ``sync`` role can save."""

    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    def save(self, snapshot: Snapshot) -> None:
        """Make the copy say what Fortnox says. Unchanged vouchers are left alone."""
        self._save_state(snapshot)
        starts = {year.start for year in snapshot.financial_years}
        for year in self.financial_years():
            if year.start not in starts:
                self._add_versions(self.vouchers(year), snapshot.fetched_at, removed=True)
        self._conn.execute(text("UPDATE financial_years SET in_fortnox = false"))
        for year in snapshot.financial_years:
            self._save_year(year)
        for year in snapshot.financial_years:
            fetched = {v.number: v for v in snapshot.vouchers if v.financial_year == year}
            if fetched or snapshot.complete:
                current = {v.number: v for v in self.vouchers(year)}
                changed = [v for number, v in fetched.items() if current.get(number) != v]
                gone = [v for number, v in current.items() if number not in fetched]
                self._add_versions(changed, snapshot.fetched_at)
                if snapshot.complete:
                    self._add_versions(gone, snapshot.fetched_at, removed=True)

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
        """Debit minus credit of the year's vouchers. Opening balances are not included."""
        query = text(
            "SELECT account, sum(debit_ore)::text AS debit, sum(credit_ore)::text AS credit"
            " FROM voucher_rows r JOIN current_vouchers v ON v.id = r.voucher_id"
            " WHERE v.year_start = :year GROUP BY account ORDER BY account"
        )
        return {
            AccountNumber(row["account"]): Money(int(row["debit"]) - int(row["credit"]))
            for row in query_all(self._conn, query, year=financial_year.start)
        }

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
