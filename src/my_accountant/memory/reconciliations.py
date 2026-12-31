"""What a company reconciles, the documents for it, and what was approved.

A reconciliation is computed at every call from what was read in and from the copy of Fortnox.
Nothing is ever changed or deleted, and nothing is written to Fortnox or to the copy of it.
"""

from __future__ import annotations

import calendar
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from itertools import pairwise
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, RowMapping, bindparam, text
from sqlalchemy.dialects.postgresql import JSONB

from my_accountant.db.copy import LedgerCopy, OpeningBalancesMissing, YearNotFetched
from my_accountant.db.rows import query_all
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.calendar import Interval
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, Period, YearDeviation
from my_accountant.ledger.reconciliation import (
    AccountKind,
    BankReconciliation,
    Group,
    ReconciliationAccount,
    Row,
    Statement,
    Subledger,
    SubledgerReconciliation,
    SubledgerRow,
    Unmatched,
    book_statement,
    due_accounts,
    reconcile_bank,
    reconcile_subledger,
)
from my_accountant.memory.cases import CaseBank
from my_accountant.memory.profile import ProfileError, ProfileErrorCode, ProfileStore
from my_accountant.rules.booking import AccountingMethod

_DAY = timedelta(days=1)
_SWEDEN = ZoneInfo("Europe/Stockholm")


class Status(StrEnum):
    MISSING = "MISSING"
    BALANCED = "BALANCED"
    DIFFERS = "DIFFERS"
    EXPLAINED = "EXPLAINED"
    APPROVED = "APPROVED"
    CHANGED = "CHANGED"
    """Approved, but with other figures than now."""

    @property
    def label(self) -> str:
        """The status in Swedish."""
        return {
            "MISSING": "saknar underlag",
            "BALANCED": "stämmer",
            "DIFFERS": "avviker",
            "EXPLAINED": "förklarad",
            "APPROVED": "godkänd",
            "CHANGED": "ändrad efter godkännandet",
        }[self]


class Source(StrEnum):
    BANK = "BANK"
    BOOK = "BOOK"
    SUBLEDGER = "SUBLEDGER"


class OpeningSource(StrEnum):
    """Where the balance comes from that a year in the copy begins with."""

    FORTNOX = "FORTNOX"
    PREVIOUS_YEAR = "PREVIOUS_YEAR"
    """Fortnox has none yet, so it is what the year before ended with."""
    FIRST_YEAR = "FIRST_YEAR"
    """Counted from zero, since Fortnox has none and no year before."""


class RefusalCode(StrEnum):
    ALREADY_FETCHED = "ALREADY_FETCHED"
    ACCOUNT_TAKEN = "ACCOUNT_TAKEN"
    WRONG_DATE = "WRONG_DATE"
    NOT_DUE = "NOT_DUE"
    OUTDATED = "OUTDATED"
    INCOMPLETE = "INCOMPLETE"
    UNEXPLAINED_DIFFERENCE = "UNEXPLAINED_DIFFERENCE"
    NOT_APPROVED = "NOT_APPROVED"


class ReconciliationRefused(ValueError):
    """Why nothing was saved, in Swedish."""

    def __init__(self, code: RefusalCode, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Missing:
    """Days without a document, or where one does not begin where the one before ended."""

    source: Source
    start: date
    end: date
    ledger_account: AccountNumber | None = None
    """For ``BOOK``."""
    jump: Money | None = None
    """How much the balance jumps from ``start`` to ``end``. None if the days are missing."""


@dataclass(frozen=True, slots=True)
class SavedGroup:
    id: UUID
    group: Group


@dataclass(frozen=True, slots=True)
class Explanation:
    text: str
    case_number: int | None
    by: str
    at: datetime


@dataclass(frozen=True, slots=True)
class Approval:
    figures: str
    bank_or_subledger: Money
    book: Money
    by: str
    at: datetime


@dataclass(frozen=True, slots=True)
class BookSource:
    """The copy of Fortnox that the ledger's side comes from."""

    fetched_at: datetime
    opening: OpeningSource


@dataclass(frozen=True, slots=True)
class AccountReconciliation:
    account: ReconciliationAccount
    month: Period
    start: date
    end: date
    status: Status
    figures: str | None
    """A short code for the figures. None when something is missing."""
    missing: tuple[Missing, ...]
    result: BankReconciliation | SubledgerReconciliation | None
    groups: tuple[SavedGroup, ...]
    explanation: Explanation | None
    """Only one that was given for these figures."""
    approval: Approval | None
    """The one that applies, even when the figures have changed since."""
    book_source: BookSource | None
    """For the year that the period ends in. None if the copy has no day of it there."""


@dataclass(frozen=True, slots=True)
class _FetchedYear:
    """A year in the copy, and how much of it is known."""

    year: FinancialYear
    end: date
    """The day of the fetch, or the end of the year if that was before."""
    opening: dict[AccountNumber, Money]
    source: BookSource


@dataclass(frozen=True, slots=True)
class _Computed:
    start: date
    end: date
    missing: tuple[Missing, ...]
    result: BankReconciliation | SubledgerReconciliation | None
    groups: tuple[SavedGroup, ...] = ()


class ReconciliationStore:
    """The reconciliations of the tenant of the given transaction."""

    def __init__(self, conn: Connection, financial_years: Sequence[FinancialYear]) -> None:
        self._conn = conn
        self._years = tuple(financial_years)
        # What has been read and computed since the last change, so that a calendar with many
        # months does not read the same documents for each of them.
        self._known: dict[object, Any] = {}

    def _once[T](self, key: object, find: Callable[[], T]) -> T:
        if key not in self._known:
            self._known[key] = find()
        return self._known[key]

    # --- What is reconciled ---

    def accounts(self) -> tuple[ReconciliationAccount, ...]:
        """Everything that is or has been reconciled, in the order it was added."""
        ends = {
            row["account_id"]: row["last_day"]
            for row in self._select("SELECT * FROM reconciliation_account_ends")
        }
        found: list[ReconciliationAccount] = []
        for row in self._select("SELECT * FROM reconciliation_accounts"):
            last_day = ends.get(row["id"])
            if last_day is None or last_day >= row["valid_from"]:
                found.append(
                    ReconciliationAccount(
                        str(row["id"]),
                        AccountKind(row["kind"]),
                        row["name"],
                        tuple(AccountNumber(number) for number in row["accounts"]),
                        Interval(row["interval"]),
                        row["valid_from"],
                        last_day,
                    )
                )
        return tuple(found)

    def add_account(
        self,
        kind: AccountKind,
        name: str,
        accounts: Sequence[AccountNumber],
        interval: Interval,
        valid_from: date,
        by: str,
        valid_to: date | None = None,
    ) -> ReconciliationAccount:
        self._lock()
        _require(name, "det saknas ett namn")
        new_id = uuid4()
        account = ReconciliationAccount(
            str(new_id), kind, name.strip(), tuple(accounts), interval, valid_from, valid_to
        )
        self._require_free(account)
        self._add(
            "reconciliation_accounts",
            by,
            id=new_id,
            kind=kind,
            name=account.name,
            accounts=[number.value for number in account.accounts],
            interval=interval,
            valid_from=valid_from,
        )
        if valid_to:
            self._add("reconciliation_account_ends", by, account_id=new_id, last_day=valid_to)
        return account

    def end_account(self, account_id: str, last_day: date, by: str) -> None:
        """Stop after a day. If it is before the first one, the account was a mistake."""
        self._lock()
        account = self._account(account_id)
        if last_day >= account.valid_from:
            self._require_free(replace(account, valid_to=last_day))
        self._add("reconciliation_account_ends", by, account_id=UUID(account.id), last_day=last_day)

    def _require_free(self, account: ReconciliationAccount) -> None:
        """Refuse an account in the ledger that something else reconciles on the same days."""
        for other in self.accounts():
            shared = set(other.accounts) & set(account.accounts)
            overlaps = (other.valid_to is None or other.valid_to >= account.valid_from) and (
                account.valid_to is None or account.valid_to >= other.valid_from
            )
            if other.id != account.id and shared and overlaps:
                numbers = ", ".join(str(number.value) for number in shared)
                raise ReconciliationRefused(
                    RefusalCode.ACCOUNT_TAKEN, f"{numbers} stäms redan av i {other.name}"
                )

    def due(self, month: Period) -> tuple[ReconciliationAccount, ...]:
        """What is to be reconciled as of the end of the month."""
        return self._due(self.accounts(), month)

    def _due(
        self, accounts: Sequence[ReconciliationAccount], month: Period
    ) -> tuple[ReconciliationAccount, ...]:
        end = _month_end(month)
        in_business = [self._in_business(account) for account in accounts]
        there = [account for account in in_business if account and account.valid_from <= end]
        method = AccountingMethod.ACCRUAL
        if any(account.kind != AccountKind.BANK for account in there):
            method = self._method(end)
        due = {account.id for account in due_accounts(there, month, self._years, method)}
        return tuple(account for account in accounts if account.id in due)

    def _in_business(self, account: ReconciliationAccount) -> ReconciliationAccount | None:
        """The account from the first day of the business to its last, if it applied then."""
        start, end = account.valid_from, account.valid_to
        if self._years and self._years[0].deviation == YearDeviation.STARTED:
            start = max(start, self._years[0].start)
        if self._years and self._years[-1].deviation == YearDeviation.CEASED:
            end = min(end or date.max, self._years[-1].end)
        return None if end and end < start else replace(account, valid_from=start, valid_to=end)

    def _method(self, day: date) -> AccountingMethod:
        profile = self._once("profile", ProfileStore(self._conn).current)
        for value in reversed(profile.accounting_method if profile else ()):
            if value.valid_from <= day:
                return value.value
        raise ProfileError(
            ProfileErrorCode.INCOMPLETE_PROFILE, f"saknar värde {day}", "accounting_method"
        )

    # --- Documents ---

    def add_bank_statement(
        self, account_id: str, statement: Statement, file_name: str, by: str
    ) -> None:
        self._lock()
        account = self._account(account_id)
        if account.kind != AccountKind.BANK:
            raise ValueError(f"{account.name} är en reskontra och har inget kontoutdrag")
        self._add_statement(statement, file_name, by, account_id=UUID(account.id))

    def add_book_statement(
        self, ledger_account: AccountNumber, statement: Statement, file_name: str, by: str
    ) -> None:
        self._lock()
        if not any(ledger_account in account.accounts for account in self.accounts()):
            raise LookupError(f"{ledger_account.value} stäms inte av")
        fetched = _Timeline(self._from_copy(ledger_account), Source.BOOK, ledger_account)
        found = fetched.between(statement.start, statement.end)
        if isinstance(found, Statement) or all(m.jump is not None for m in found):
            last = max(year.source.fetched_at for year in self._fetched_years())
            raise ReconciliationRefused(
                RefusalCode.ALREADY_FETCHED,
                f"bokföringen för {ledger_account.value} hämtades från Fortnox"
                f" {last.astimezone(_SWEDEN).date()} och används redan för de dagarna",
            )
        self._add_statement(statement, file_name, by, ledger_account=ledger_account.value)

    def _add_statement(self, statement: Statement, file_name: str, by: str, **of: object) -> None:
        self._add(
            "reconciliation_statements",
            by,
            start_date=statement.start,
            end_date=statement.end,
            opening_ore=statement.opening.ore,
            closing_ore=statement.closing.ore,
            rows=[_saved(row) for row in statement.rows],
            file_name=file_name,
            **of,
        )

    def add_subledger(self, account_id: str, subledger: Subledger, file_name: str, by: str) -> None:
        self._lock()
        account = self._account(account_id)
        if account.kind != subledger.kind:
            raise ValueError(f"{account.name} är inte en reskontra av samma slag")
        month = Period(subledger.as_of.year, subledger.as_of.month)
        if not self._due([account], month) or self._days(account, month)[1] != subledger.as_of:
            raise ReconciliationRefused(
                RefusalCode.WRONG_DATE,
                f"reskontran gäller {subledger.as_of}, som inte är sista dagen i en period"
                f" för {account.name}",
            )
        self._add(
            "reconciliation_subledgers",
            by,
            account_id=UUID(account.id),
            as_of=subledger.as_of,
            total_ore=subledger.total.ore,
            rows=[
                {
                    "counterparty": row.counterparty,
                    "invoice": row.invoice,
                    "remaining_ore": row.remaining.ore,
                    "due_date": row.due_date.isoformat() if row.due_date else None,
                }
                for row in subledger.rows
            ],
            file_name=file_name,
        )

    # --- The reconciliation ---

    def reconciliation(self, account_id: str, month: Period) -> AccountReconciliation:
        """One account as of the end of the month, from everything that has been read in."""
        account = self._account(account_id)
        computed = self._compute(account, month)
        figures = _figures(account, month, computed) if computed.result else None
        explanations, decisions = (
            [
                row
                for row in self._select(
                    f"SELECT * FROM {table} WHERE account_id = :account", account=UUID(account.id)
                )
                if row["month"] == str(month)
            ]
            for table in ("reconciliation_explanations", "reconciliation_decisions")
        )
        explanation = next(
            (
                Explanation(row["text"], row["case_number"], row["by"], row["at"])
                for row in reversed(explanations)
                if row["figures"] == figures
            ),
            None,
        )
        approval = _approval(decisions[-1]) if decisions and decisions[-1]["approved"] else None
        if approval:
            status = Status.APPROVED if approval.figures == figures else Status.CHANGED
        elif computed.result is None:
            status = Status.MISSING
        elif computed.result.is_balanced:
            status = Status.BALANCED
        else:
            status = Status.EXPLAINED if explanation else Status.DIFFERS
        return AccountReconciliation(
            account,
            month,
            computed.start,
            computed.end,
            status,
            figures,
            computed.missing,
            computed.result,
            computed.groups,
            explanation,
            approval,
            self._book_source(computed.start, computed.end),
        )

    def _compute(
        self, account: ReconciliationAccount, month: Period, new: Group | None = None
    ) -> _Computed:
        """The figures, and with ``new`` whether it can be added to the groups of the month."""
        if not self._due([account], month):
            raise ReconciliationRefused(
                RefusalCode.NOT_DUE, f"{account.name} stäms inte av per {month}"
            )
        if account.kind != AccountKind.BANK:
            return self._compute_subledger(account, month)
        bank = self._once(
            ("bank", account.id),
            lambda: _Timeline(
                self._statements("account_id = :key", UUID(account.id)), Source.BANK, None
            ),
        )
        [number] = account.accounts
        book = self._book(number)
        groups = self._once(("groups", account.id), lambda: self._groups(account))
        earlier: dict[Period, _Computed] = self._once(("computed", account.id), lambda: {})
        carried = Unmatched((), ())
        computed: _Computed | None = None
        for each in _months(account.valid_from, month):
            if each in earlier and not (new and each == month):
                computed = earlier[each]
                before = computed.result
                carried = Unmatched((), ())
                if isinstance(before, BankReconciliation):
                    carried = before.unmatched
                continue
            if not self._due([account], each):
                continue
            start, end = self._days(account, each)
            in_bank, in_book = bank.between(start, end), book.between(start, end)
            if isinstance(in_bank, Statement) and isinstance(in_book, Statement):
                there = _there(groups, carried, in_bank, in_book)
                using = [g.group for g in there] + ([new] if new and each == month else [])
                result = reconcile_bank(in_bank, in_book, carried, using)
                carried = result.unmatched
                computed = _Computed(start, end, (), result, there)
            else:
                # What was unmatched before is unknown after a period that is not complete.
                carried = Unmatched((), ())
                missing = [m for m in (in_bank, in_book) if not isinstance(m, Statement)]
                computed = _Computed(start, end, tuple(m for part in missing for m in part), None)
            if not (new and each == month):
                earlier[each] = computed
        assert computed is not None  # the month itself is due
        return computed

    def _compute_subledger(self, account: ReconciliationAccount, month: Period) -> _Computed:
        start, end = self._days(account, month)
        missing: list[Missing] = []
        documents = [
            row
            for row in self._select(
                "SELECT * FROM reconciliation_subledgers WHERE account_id = :account",
                account=UUID(account.id),
            )
            if row["as_of"] == end
        ]
        if not documents:
            missing.append(Missing(Source.SUBLEDGER, end, end))
        book: list[Statement] = []
        for number in account.accounts:
            found = self._book(number).between(end, end)
            if isinstance(found, Statement):
                book.append(found)
            else:
                missing.extend(found)
        if missing:
            return _Computed(start, end, tuple(missing), None)
        total = Money(documents[-1]["total_ore"])
        # The rows were checked against the total before they were saved.
        whole = SubledgerRow("", "", total)
        subledger = Subledger(account.kind, end, total, (whole,))
        return _Computed(start, end, (), reconcile_subledger(subledger, book))

    def _days(self, account: ReconciliationAccount, month: Period) -> tuple[date, date]:
        """The first and last day of the period that ends in a month when it is due."""
        end = _month_end(month)
        year = next((y for y in self._years if month in y.periods()), None)
        if year:
            end = min(end, year.end)
        interval = account.interval
        if account.kind != AccountKind.BANK and self._method(end) == AccountingMethod.CASH:
            interval = Interval.YEAR
        match interval:
            case Interval.MONTH:
                start = date(month.year, month.month, 1)
            case Interval.QUARTER:
                start = date(month.year, (month.month - 1) // 3 * 3 + 1, 1)
            case Interval.YEAR:
                if year is None:
                    raise ValueError(f"räkenskapsåret för {month} saknas")
                start = year.start
        there = self._in_business(account) or account
        return max(start, there.valid_from), min(end, there.valid_to or end)

    # --- What a person decides ---

    def pair(self, account_id: str, month: Period, group: Group, by: str) -> UUID:
        """Say that rows belong together. They must be there in the period."""
        self._lock()
        account = self._account(account_id)
        if account.kind != AccountKind.BANK:
            raise ValueError(f"{account.name} är en reskontra och har inga rader att para ihop")
        plain = Group(
            tuple(replace(row, balance=None) for row in group.in_bank),
            tuple(replace(row, balance=None) for row in group.in_book),
        )
        if self._compute(account, month, plain).result is None:
            raise ReconciliationRefused(
                RefusalCode.INCOMPLETE, f"{account.name} {month} saknar underlag"
            )
        group_id = uuid4()
        self._add(
            "reconciliation_groups",
            by,
            account_id=UUID(account.id),
            id=group_id,
            in_bank=[_saved(row) for row in plain.in_bank],
            in_book=[_saved(row) for row in plain.in_book],
        )
        return group_id

    def unpair(self, group_id: UUID, by: str) -> None:
        self._lock()
        if not self._select("SELECT id FROM reconciliation_groups WHERE id = :id", id=group_id):
            raise LookupError(f"gruppen {group_id} finns inte")
        self._add("reconciliation_ungrouped", by, group_id=group_id)

    def explain(
        self,
        account_id: str,
        month: Period,
        figures: str,
        explanation: str,
        by: str,
        case_number: int | None = None,
    ) -> AccountReconciliation:
        self._lock()
        _require(explanation, "det saknas en förklaring")
        self._shown(account_id, month, figures)
        if case_number is not None and CaseBank(self._conn).get(case_number) is None:
            raise LookupError(f"ärende {case_number} finns inte")
        self._add(
            "reconciliation_explanations",
            by,
            account_id=UUID(account_id),
            month=str(month),
            figures=figures,
            text=explanation.strip(),
            case_number=case_number,
        )
        return self.reconciliation(account_id, month)

    def approve(
        self, account_id: str, month: Period, figures: str, by: str
    ) -> AccountReconciliation:
        """Approve the figures that were shown."""
        self._lock()
        shown = self._shown(account_id, month, figures)
        assert shown.result is not None
        if not shown.result.is_balanced and shown.explanation is None:
            raise ReconciliationRefused(
                RefusalCode.UNEXPLAINED_DIFFERENCE,
                f"{shown.account.name} {month} skiljer {shown.result.difference} kr eller har"
                " omatchade rader, och saknar förklaring",
            )
        self._add(
            "reconciliation_decisions",
            by,
            account_id=UUID(account_id),
            month=str(month),
            approved=True,
            figures=figures,
            result=_content(shown.result),
        )
        return self.reconciliation(account_id, month)

    def withdraw(self, account_id: str, month: Period, by: str) -> AccountReconciliation:
        self._lock()
        if self.reconciliation(account_id, month).approval is None:
            raise ReconciliationRefused(RefusalCode.NOT_APPROVED, f"{month} är inte godkänd")
        self._add(
            "reconciliation_decisions",
            by,
            account_id=UUID(account_id),
            month=str(month),
            approved=False,
            figures=None,
            result=None,
        )
        return self.reconciliation(account_id, month)

    def _shown(self, account_id: str, month: Period, figures: str) -> AccountReconciliation:
        """The reconciliation, if it still has the figures that the person saw."""
        now = self.reconciliation(account_id, month)
        if now.result is None:
            raise ReconciliationRefused(
                RefusalCode.INCOMPLETE, f"{now.account.name} {month} saknar underlag"
            )
        if now.figures != figures:
            raise ReconciliationRefused(
                RefusalCode.OUTDATED,
                f"siffrorna för {now.account.name} {month} har ändrats sedan de visades",
            )
        return now

    # --- Loading and saving ---

    def _account(self, account_id: str) -> ReconciliationAccount:
        for account in self.accounts():
            if account.id == account_id:
                return account
        raise LookupError(f"avstämningskontot {account_id} finns inte")

    def _book(self, number: AccountNumber) -> _Timeline:
        return self._once(
            ("book", number.value),
            # The copy comes last, so that it decides each day that it has.
            lambda: _Timeline(
                self._statements("ledger_account = :key", number.value) + self._from_copy(number),
                Source.BOOK,
                number,
            ),
        )

    def _from_copy(self, number: AccountNumber) -> list[Statement]:
        """The account in every year that has been fetched, up to the day of the fetch."""
        copy = LedgerCopy(self._conn)
        return [
            book_statement(
                fetched.year.start,
                fetched.end,
                fetched.opening.get(number, Money(0)),
                (
                    Row(row.booking_date, f"{row.number} {row.text}".strip(), row.amount)
                    for row in copy.account_rows(
                        fetched.year, number, fetched.year.start, fetched.end
                    )
                    if row.amount != Money(0)
                ),
            )
            for fetched in self._fetched_years()
        ]

    def _fetched_years(self) -> list[_FetchedYear]:
        return self._once("fetched years", self._read_fetched_years)

    def _read_fetched_years(self) -> list[_FetchedYear]:
        """The years in the copy whose opening balances are known, oldest first."""
        copy = LedgerCopy(self._conn)
        years = copy.financial_years()
        found: list[_FetchedYear] = []
        for year in years:
            before = found[-1] if found and found[-1].year.end + _DAY == year.start else None
            opening: dict[AccountNumber, Money]
            source = OpeningSource.FORTNOX
            try:
                opening = copy.opening_balances(year)
            except YearNotFetched:
                continue
            except OpeningBalancesMissing:
                if before:
                    opening = dict(before.opening)
                    for number, change in copy.balances(before.year).items():
                        opening[number] = opening.get(number, Money(0)) + change
                    source = OpeningSource.PREVIOUS_YEAR
                    if before.source.opening == OpeningSource.FIRST_YEAR:
                        source = OpeningSource.FIRST_YEAR
                elif year == years[0]:
                    opening, source = {}, OpeningSource.FIRST_YEAR
                else:
                    continue
            fetched_at = copy.complete_as_of(year)
            assert fetched_at is not None  # or there would be no answer about the balances
            end = min(year.end, fetched_at.astimezone(_SWEDEN).date())
            # A year that had not begun when it was fetched has no day that is known.
            if end >= year.start:
                found.append(_FetchedYear(year, end, opening, BookSource(fetched_at, source)))
        return found

    def _book_source(self, start: date, end: date) -> BookSource | None:
        for fetched in self._fetched_years():
            if fetched.year.start <= end <= fetched.year.end and fetched.end >= start:
                return fetched.source
        return None

    def _statements(self, condition: str, key: object) -> list[Statement]:
        """The statements in the order they were read in."""
        return [
            Statement(
                row["start_date"],
                row["end_date"],
                Money(row["opening_ore"]),
                Money(row["closing_ore"]),
                tuple(_loaded(saved) for saved in row["rows"]),
            )
            for row in self._select(
                f"SELECT * FROM reconciliation_statements WHERE {condition}", key=key
            )
        ]

    def _groups(self, account: ReconciliationAccount) -> list[SavedGroup]:
        rows = self._select(
            "SELECT * FROM reconciliation_groups AS g WHERE account_id = :account AND NOT EXISTS"
            " (SELECT FROM reconciliation_ungrouped AS u WHERE u.group_id = g.id)",
            account=UUID(account.id),
        )
        return [
            SavedGroup(
                row["id"],
                Group(
                    tuple(_loaded(saved) for saved in row["in_bank"]),
                    tuple(_loaded(saved) for saved in row["in_book"]),
                ),
            )
            for row in rows
        ]

    def _select(self, query: str, **params: object) -> list[RowMapping]:
        return self._once(
            (query, *params.values()),
            lambda: query_all(self._conn, text(f"{query} ORDER BY position"), **params),
        )

    def _add(self, table: str, by: str, **values: object) -> None:
        _require(by, "det saknas vem som gör ändringen")
        values |= {"by": by, "at": datetime.now(UTC)}
        names = ", ".join(values)
        marks = ", ".join(f":{name}" for name in values)
        query = text(f"INSERT INTO {table} ({names}) VALUES ({marks})").bindparams(
            *(
                bindparam(name, type_=JSONB(none_as_null=True))
                for name in ("rows", "in_bank", "in_book", "result")
                if name in values
            )
        )
        self._conn.execute(query, values)
        self._known.clear()

    def _lock(self) -> None:
        """One change at a time in each company, so that none is built on old figures."""
        self._known.clear()
        self._conn.execute(
            text(
                "SELECT pg_advisory_xact_lock("
                "hashtextextended('reconciliation ' || current_setting('app.tenant_id'), 0))"
            )
        )


class _Timeline:
    """The statements of one account, laid over each other. The last one decides each day."""

    def __init__(
        self, statements: Iterable[Statement], source: Source, number: AccountNumber | None
    ) -> None:
        self._source, self._number = source, number
        self._parts: list[Statement] = []
        for new in statements:
            kept: list[Statement] = []
            for old in self._parts:
                if old.start < new.start:
                    kept.append(_cut(old, old.start, min(old.end, new.start - _DAY)))
                if old.end > new.end:
                    kept.append(_cut(old, max(old.start, new.end + _DAY), old.end))
            self._parts = [*kept, new]
        self._parts.sort(key=lambda part: part.start)

    def between(self, start: date, end: date) -> Statement | tuple[Missing, ...]:
        """One statement for the days, or what is missing for there to be one."""
        parts = [
            _cut(part, max(part.start, start), min(part.end, end))
            for part in self._parts
            if part.start <= end and part.end >= start
        ]
        missing: list[Missing] = []
        day = start
        for part in parts:
            if part.start > day:
                missing.append(self._missing(day, part.start - _DAY))
            day = part.end + _DAY
        if day <= end:
            missing.append(self._missing(day, end))
        for earlier, later in pairwise(parts):
            jump = later.opening - earlier.closing
            if later.start == earlier.end + _DAY and jump != Money(0):
                missing.append(replace(self._missing(earlier.end, later.start), jump=jump))
        if missing:
            return tuple(sorted(missing, key=lambda m: m.start))
        rows = tuple(row for part in parts for row in part.rows)
        return Statement(start, end, parts[0].opening, parts[-1].closing, rows)

    def _missing(self, start: date, end: date) -> Missing:
        return Missing(self._source, start, end, self._number)


def _cut(statement: Statement, start: date, end: date) -> Statement:
    """Some of the days. The balances on the rows were checked when they were read in, and
    are left out, since the rows need not be in the order of the days."""
    before = _sum(row for row in statement.rows if row.date < start)
    rows = tuple(replace(row, balance=None) for row in statement.rows if start <= row.date <= end)
    opening = statement.opening + before
    return Statement(start, end, opening, opening + _sum(rows), rows)


def _there(
    groups: Iterable[SavedGroup], carried: Unmatched, bank: Statement, book: Statement
) -> tuple[SavedGroup, ...]:
    """The groups whose rows are all there and not in another group."""
    in_bank, in_book = Counter(carried.in_bank + bank.rows), Counter(carried.in_book + book.rows)
    found: list[SavedGroup] = []
    for saved in groups:
        of_bank, of_book = Counter(saved.group.in_bank), Counter(saved.group.in_book)
        if of_bank <= in_bank and of_book <= in_book:
            in_bank -= of_bank
            in_book -= of_book
            found.append(saved)
    return tuple(found)


def _content(result: BankReconciliation | SubledgerReconciliation) -> dict[str, Any]:
    if isinstance(result, SubledgerReconciliation):
        return {"other": result.subledger_balance.ore, "book": result.book_balance.ore}
    return {
        "other": result.bank_balance.ore,
        "book": result.book_balance.ore,
        "opening_difference": result.opening_difference.ore,
        "in_bank": [_saved(row) for row in result.unmatched.in_bank],
        "in_book": [_saved(row) for row in result.unmatched.in_book],
    }


def _figures(account: ReconciliationAccount, month: Period, computed: _Computed) -> str:
    assert computed.result is not None
    content = [
        account.id,
        str(month),
        computed.start.isoformat(),
        computed.end.isoformat(),
        _content(computed.result),
    ]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:8].upper()


def _approval(row: RowMapping) -> Approval:
    result = row["result"]
    return Approval(
        row["figures"], Money(result["other"]), Money(result["book"]), row["by"], row["at"]
    )


def _saved(row: Row) -> dict[str, Any]:
    return {
        "date": row.date.isoformat(),
        "text": row.text,
        "ore": row.amount.ore,
        "balance": row.balance.ore if row.balance is not None else None,
    }


def _loaded(saved: dict[str, Any]) -> Row:
    balance = saved["balance"]
    return Row(
        date.fromisoformat(saved["date"]),
        saved["text"],
        Money(saved["ore"]),
        None if balance is None else Money(balance),
    )


def _sum(rows: Iterable[Row]) -> Money:
    return sum((row.amount for row in rows), Money(0))


def _month_end(month: Period) -> date:
    return date(month.year, month.month, calendar.monthrange(month.year, month.month)[1])


def _months(first: date, last: Period) -> Iterable[Period]:
    for index in range(first.year * 12 + first.month - 1, last.year * 12 + last.month):
        yield Period(index // 12, index % 12 + 1)


def _require(value: str, problem: str) -> None:
    if not value.strip():
        raise ValueError(problem)
