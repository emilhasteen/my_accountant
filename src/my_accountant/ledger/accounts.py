"""Account numbers with the structure of the BAS chart of accounts."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import IntEnum

_FOUR_DIGITS = re.compile(r"[0-9]{4}")


class AccountClass(IntEnum):
    """The first digit of an account number. ``label`` is the Swedish name."""

    ASSETS = 1
    EQUITY_AND_LIABILITIES = 2
    OPERATING_INCOME = 3
    COSTS_4 = 4
    COSTS_5 = 5
    COSTS_6 = 6
    COSTS_7 = 7
    FINANCIAL_ITEMS = 8

    @property
    def label(self) -> str:
        return _LABELS[self]


_LABELS = {
    AccountClass.ASSETS: "Tillgångar",
    AccountClass.EQUITY_AND_LIABILITIES: "Eget kapital och skulder",
    AccountClass.OPERATING_INCOME: "Rörelsens inkomster",
    AccountClass.COSTS_4: "Kostnader",
    AccountClass.COSTS_5: "Kostnader",
    AccountClass.COSTS_6: "Kostnader",
    AccountClass.COSTS_7: "Kostnader",
    AccountClass.FINANCIAL_ITEMS: "Finansiella poster m.m.",
}


@dataclass(frozen=True, slots=True)
class AccountNumber:
    """A possible account number, 1000-8999. Whether the account exists is
    decided by the chart of accounts, not here."""

    value: int

    def __post_init__(self) -> None:
        if not 1000 <= self.value <= 8999:
            raise ValueError(f"Not an account number in class 1-8: {self.value}")

    @classmethod
    def parse(cls, text: str) -> AccountNumber:
        if _FOUR_DIGITS.fullmatch(text) is None:
            raise ValueError(f"An account number has four digits: {text!r}")
        return cls(int(text))

    @property
    def account_class(self) -> AccountClass:
        return AccountClass(self.value // 1000)

    def is_balance_sheet(self) -> bool:
        return self.account_class <= AccountClass.EQUITY_AND_LIABILITIES

    def is_income_statement(self) -> bool:
        return not self.is_balance_sheet()
