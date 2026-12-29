"""Reconciliation: does the ledger agree with the bank and with the subledgers?

A document that does not add up is refused, so that a misread amount never gives a result.
"""

from __future__ import annotations

import calendar
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.calendar import Interval
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, Period
from my_accountant.rules.booking import AccountingMethod

MATCH_DAYS = 5
"""How many days there may be between a row in the bank and the same one in the ledger."""

_ZERO = Money(0)


class AccountKind(StrEnum):
    BANK = "BANK"
    """Any account with a statement from outside, such as savings or the tax account."""
    RECEIVABLES = "RECEIVABLES"
    PAYABLES = "PAYABLES"


class ReconciliationErrorCode(StrEnum):
    DOES_NOT_ADD_UP = "DOES_NOT_ADD_UP"
    DATE_OUTSIDE_STATEMENT = "DATE_OUTSIDE_STATEMENT"
    WRONG_DATE = "WRONG_DATE"
    OPENING_BALANCE_MISSING = "OPENING_BALANCE_MISSING"
    UNEQUAL_GROUP = "UNEQUAL_GROUP"
    UNKNOWN_ROW = "UNKNOWN_ROW"


@dataclass(frozen=True, slots=True)
class Row:
    date: date
    text: str
    amount: Money
    """Positive when the account grows. In the ledger: debit minus credit."""
    balance: Money | None = None
    """The balance after the row, when the document says it."""


class ReconciliationError(ValueError):
    """Why there is no result, in Swedish."""

    def __init__(
        self,
        code: ReconciliationErrorCode,
        message: str,
        *,
        difference: Money | None = None,
        row: Row | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.difference = difference
        """What the document says minus what its rows add up to."""
        self.row = row


@dataclass(frozen=True, slots=True)
class ReconciliationAccount:
    """Something that a business reconciles, and how often."""

    id: str
    kind: AccountKind
    name: str
    accounts: tuple[AccountNumber, ...]
    interval: Interval
    valid_from: date
    valid_to: date | None = None

    def __post_init__(self) -> None:
        if not self.accounts or len(set(self.accounts)) < len(self.accounts):
            raise ValueError(f"{self.name}: ange minst ett konto, och varje konto en gång")
        if self.kind == AccountKind.BANK and len(self.accounts) > 1:
            raise ValueError(f"{self.name}: ett bankkonto har ett enda konto i bokföringen")
        if not all(account.is_balance_sheet() for account in self.accounts):
            raise ValueError(f"{self.name}: bara balanskonton kan stämmas av")
        if self.valid_to and self.valid_to < self.valid_from:
            raise ValueError(f"{self.name}: slutar {self.valid_to}, före {self.valid_from}")


@dataclass(frozen=True, slots=True)
class Statement:
    """An account from the bank or the ledger, with rows either oldest or newest first."""

    start: date
    end: date
    opening: Money
    closing: Money
    rows: tuple[Row, ...]

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError(f"utdraget slutar {self.end}, före det börjar {self.start}")
        for row in self.rows:
            if not self.start <= row.date <= self.end:
                raise ReconciliationError(
                    ReconciliationErrorCode.DATE_OUTSIDE_STATEMENT,
                    f"raden {row.date} ligger utanför {self.start}–{self.end}",
                    row=row,
                )
        newest_first = _wrong_balance(self.opening, self.rows[::-1])
        wrong = _wrong_balance(self.opening, self.rows) if newest_first else None
        if wrong and self.rows[0].date > self.rows[-1].date:
            wrong = newest_first
        difference = self.closing - self.opening - _total(self.rows)
        if wrong or difference != _ZERO:
            row, off = wrong or (None, difference)
            where = f"saldot på raden {row.date} {row.text}" if row else "det utgående saldot"
            raise ReconciliationError(
                ReconciliationErrorCode.DOES_NOT_ADD_UP,
                f"{where} skiljer {off} kr från det som raderna ger",
                difference=off,
                row=row,
            )


def book_statement(start: date, end: date, opening: Money | None, rows: Iterable[Row]) -> Statement:
    """The statement of an account in the ledger, from its opening balance and its rows."""
    if opening is None:
        raise ReconciliationError(
            ReconciliationErrorCode.OPENING_BALANCE_MISSING,
            f"den ingående balansen {start} saknas",
        )
    rows = tuple(rows)
    return Statement(start, end, opening, opening + _total(rows), rows)


@dataclass(frozen=True, slots=True)
class SubledgerRow:
    counterparty: str
    invoice: str
    remaining: Money
    """What is left to pay. Negative for a credit note."""
    due_date: date | None = None


@dataclass(frozen=True, slots=True)
class Subledger:
    """The unpaid invoices on a day. The total is positive for debts as well as for claims."""

    kind: AccountKind
    as_of: date
    total: Money
    rows: tuple[SubledgerRow, ...]

    def __post_init__(self) -> None:
        if self.kind == AccountKind.BANK:
            raise ValueError("ett bankkonto är ingen reskontra")
        difference = self.total - sum((row.remaining for row in self.rows), _ZERO)
        if difference != _ZERO:
            raise ReconciliationError(
                ReconciliationErrorCode.DOES_NOT_ADD_UP,
                f"slutsumman skiljer {difference} kr från det som fakturorna ger",
                difference=difference,
            )


@dataclass(frozen=True, slots=True)
class Group:
    """Rows that a person has said belong together, on one side or both."""

    in_bank: tuple[Row, ...]
    in_book: tuple[Row, ...]


@dataclass(frozen=True, slots=True)
class Unmatched:
    """Rows that are only on one side, oldest first."""

    in_bank: tuple[Row, ...]
    in_book: tuple[Row, ...]


@dataclass(frozen=True, slots=True)
class BankReconciliation:
    bank_balance: Money
    book_balance: Money
    opening_difference: Money
    """The part of the difference that was there before the period and no row explains."""
    unmatched: Unmatched

    @property
    def difference(self) -> Money:
        return self.bank_balance - self.book_balance

    @property
    def is_balanced(self) -> bool:
        """No difference, and no errors that happen to cancel each other out."""
        left = self.unmatched
        return self.difference == _ZERO and not left.in_bank and not left.in_book


@dataclass(frozen=True, slots=True)
class SubledgerReconciliation:
    subledger_balance: Money
    book_balance: Money
    """With the same sign as the subledger, so a debt is positive."""

    @property
    def difference(self) -> Money:
        return self.subledger_balance - self.book_balance

    @property
    def is_balanced(self) -> bool:
        return self.difference == _ZERO


def reconcile_bank(
    bank: Statement, book: Statement, carried: Unmatched, groups: Sequence[Group]
) -> BankReconciliation:
    """Compare the bank with the ledger. ``carried`` is what was unmatched the time before."""
    if (bank.start, bank.end) != (book.start, book.end):
        raise ReconciliationError(
            ReconciliationErrorCode.WRONG_DATE,
            f"kontoutdraget gäller {bank.start}–{bank.end} men bokföringen {book.start}–{book.end}",
        )
    in_bank = Counter(carried.in_bank + bank.rows)
    in_book = Counter(carried.in_book + book.rows)
    for group in groups:
        _take(in_bank, group.in_bank)
        _take(in_book, group.in_book)
        difference = _total(group.in_bank) - _total(group.in_book)
        if difference != _ZERO:
            raise ReconciliationError(
                ReconciliationErrorCode.UNEQUAL_GROUP,
                f"raderna som paras ihop skiljer {difference} kr",
                difference=difference,
            )
    before = _total(carried.in_bank) - _total(carried.in_book)
    return BankReconciliation(
        bank_balance=bank.closing,
        book_balance=book.closing,
        opening_difference=bank.opening - book.opening - before,
        unmatched=_match(in_bank, in_book),
    )


def reconcile_subledger(subledger: Subledger, book: Sequence[Statement]) -> SubledgerReconciliation:
    """Compare a subledger with its accounts in the ledger, one statement for each."""
    if not book:
        raise ValueError("ange minst ett konto i bokföringen")
    for statement in book:
        if statement.end != subledger.as_of:
            raise ReconciliationError(
                ReconciliationErrorCode.WRONG_DATE,
                f"reskontran gäller {subledger.as_of} men bokföringen {statement.end}",
            )
    balance = sum((statement.closing for statement in book), _ZERO)
    return SubledgerReconciliation(
        subledger.total, -balance if subledger.kind == AccountKind.PAYABLES else balance
    )


def due_accounts(
    accounts: Sequence[ReconciliationAccount],
    month: Period,
    financial_years: Sequence[FinancialYear],
    method: AccountingMethod,
) -> list[ReconciliationAccount]:
    """What is to be reconciled as of the end of the month."""
    first = date(month.year, month.month, 1)
    last = first.replace(day=calendar.monthrange(month.year, month.month)[1])

    def is_due(account: ReconciliationAccount) -> bool:
        if account.valid_from > last or (account.valid_to and account.valid_to < first):
            return False
        # With the cash method, unpaid invoices are only in the ledger at the end of the
        # year (BFL 5 kap. 2 § tredje stycket).
        if account.kind != AccountKind.BANK and method == AccountingMethod.CASH:
            return _ends_year(month, financial_years)
        if account.valid_to and account.valid_to <= last:
            return True  # The last time, even if it is in the middle of a quarter or a year.
        match account.interval:
            case Interval.MONTH:
                return True
            case Interval.QUARTER:
                return month.month % 3 == 0
            case Interval.YEAR:
                return _ends_year(month, financial_years)

    return [account for account in accounts if is_due(account)]


def _ends_year(month: Period, years: Sequence[FinancialYear]) -> bool:
    for year in years:
        if month in year.periods():
            return month == year.periods()[-1]
    raise ValueError(f"räkenskapsåret för {month} saknas")


def _total(rows: Iterable[Row]) -> Money:
    return sum((row.amount for row in rows), _ZERO)


def _wrong_balance(opening: Money, rows: Sequence[Row]) -> tuple[Row, Money] | None:
    """The first row whose balance is wrong and by how much, with the oldest row first."""
    balance = opening
    for row in rows:
        balance += row.amount
        if row.balance is not None and row.balance != balance:
            return row, row.balance - balance
    return None


def _take(available: Counter[Row], rows: Iterable[Row]) -> None:
    for row in rows:
        if not available[row]:
            raise ReconciliationError(
                ReconciliationErrorCode.UNKNOWN_ROW,
                f"raden {row.date} {row.text} {row.amount} finns inte bland de omatchade",
                row=row,
            )
        available[row] -= 1


def _match(in_bank: Counter[Row], in_book: Counter[Row]) -> Unmatched:
    """Match rows of the same amount, the nearest days first, whatever order they came in."""
    in_book_by_amount: dict[Money, list[Row]] = {}
    for row in in_book:
        in_book_by_amount.setdefault(row.amount, []).append(row)
    candidates = [
        (gap, bank, book)
        for bank in in_bank
        for book in in_book_by_amount.get(bank.amount, ())
        if (gap := abs((bank.date - book.date).days)) <= MATCH_DAYS
    ]
    for _, bank, book in sorted(candidates, key=lambda c: (c[0], _order(c[1]), _order(c[2]))):
        count = min(in_bank[bank], in_book[book])
        in_bank[bank] -= count
        in_book[book] -= count
    return Unmatched(
        tuple(sorted(in_bank.elements(), key=_order)),
        tuple(sorted(in_book.elements(), key=_order)),
    )


def _order(row: Row) -> tuple[date, str, int, bool, int]:
    balance = row.balance
    return row.date, row.text, row.amount.ore, balance is not None, balance.ore if balance else 0
