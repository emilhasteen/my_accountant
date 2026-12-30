"""Reads the year of a SIE 4 file (format 4C, sie.se), and checks that it adds up.

What cannot be read is refused, never guessed. The organisation number is not read, since it
is a personal number for a sole trader.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from my_accountant.db.numbers import VoucherNumber
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import VoucherRow

_ZERO = Money(0)
_SIGNATURE = 6
"""The place of the signature among the fields of a row, after the label."""
_THIS_YEAR = "0"
_FIELD = re.compile(
    r'\s*(?:"(?P<quoted>(?:\\"|[^"])*)"(?=\s|$)'
    r'|(?P<objects>\{(?:"(?:\\"|[^"])*"|[^{}"])*\})(?=\s|$)'
    r'|(?P<plain>[^\s"{}]+)(?=\s|$))'
)
_AMOUNT = re.compile(r"-?[0-9]+(\.[0-9]{1,2}0*)?")
_ACCOUNT = re.compile(r"[0-9]{4}")


class InvalidSie(ValueError):
    """The file is not what it should be. The message is in Swedish."""


@dataclass(frozen=True, slots=True)
class SieVoucher:
    number: VoucherNumber
    booking_date: date
    description: str
    rows: tuple[VoucherRow, ...]


@dataclass(frozen=True, slots=True)
class SieFile:
    start: date
    end: date
    accounts: Mapping[AccountNumber, str]
    opening_balances: Mapping[AccountNumber, Money] | None
    """Debit minus credit, or ``None`` when the file has none at all."""
    vouchers: tuple[SieVoucher, ...]
    closing: Mapping[AccountNumber, Money]
    """What the file says that every account comes to: ``#UB``, or ``#RES`` in class 3-8."""

    def differences(self) -> tuple[tuple[AccountNumber, Money], ...]:
        """Every account that does not add up, with what the rows give minus the file."""
        found: defaultdict[AccountNumber, Money] = defaultdict(lambda: _ZERO)
        for account, amount in (self.opening_balances or {}).items():
            found[account] += amount
        for row in (row for voucher in self.vouchers for row in voucher.rows):
            found[row.account] += row.debit - row.credit
        for account, amount in self.closing.items():
            found[account] -= amount
        wrong = ((account, amount) for account, amount in found.items() if amount != _ZERO)
        return tuple(sorted(wrong, key=lambda difference: difference[0].value))


def read_sie(content: bytes) -> SieFile:
    """Read a file, or raise ``InvalidSie``."""
    reader = _Reader()
    # Not ``splitlines``, which also splits at characters that a text can hold.
    lines = re.split(r"\r\n|\r|\n", content.decode("cp437"))
    for number, line in enumerate(lines, start=1):
        try:
            reader.read(line.strip())
        except ValueError as err:
            raise InvalidSie(f"rad {number}: {err}") from err
    return reader.finish()


@dataclass(slots=True)
class _OpenVoucher:
    number: VoucherNumber
    booking_date: date
    description: str
    rows: list[VoucherRow]
    has_begun: bool = False


class _Reader:
    def __init__(self) -> None:
        self._years: list[tuple[date, date]] = []
        self._type = ""
        self._accounts: dict[AccountNumber, str] = {}
        self._opening: dict[AccountNumber, Money] = {}
        self._has_opening = False
        self._closing: dict[AccountNumber, Money] = {}
        self._vouchers: list[SieVoucher] = []
        self._open: _OpenVoucher | None = None
        self._added: list[str] | None = None
        """The fields of an added row, until the line after it has been read."""

    def read(self, line: str) -> None:
        if not line:
            return
        if self._open is not None:
            self._read_in_voucher(self._open, line)
            return
        label = line.split(maxsplit=1)[0].upper()
        match label:
            case "#SIETYP":
                self._type = _at(_fields(line), 1)
            case "#RAR":
                self._read_year(_fields(line))
            case "#KONTO":
                self._read_account(_fields(line))
            case "#IB":
                self._has_opening |= self._read_balance(_fields(line), self._opening)
            case "#UB":
                self._read_balance(_fields(line), self._closing, balance_sheet=True)
            case "#RES":
                self._read_balance(_fields(line), self._closing, balance_sheet=False)
            case "#VER":
                self._open = _voucher(_fields(line))
            case "#TRANS" | "#RTRANS" | "#BTRANS" | "{" | "}":
                raise ValueError(f"{label} hör inte till någon verifikation")
            case _:
                pass  # The standard says to skip what is not known.

    def finish(self) -> SieFile:
        if self._open is not None:
            raise InvalidSie(f"verifikation {self._open.number} har inget slut")
        if self._type != "4":
            raise InvalidSie("det är inte en SIE-fil av typ 4")
        if len(self._years) != 1:
            raise InvalidSie("räkenskapsåret saknas eller står flera gånger")
        [(start, end)] = self._years
        opening = self._opening if self._has_opening else None
        vouchers = tuple(self._vouchers)
        return SieFile(start, end, self._accounts, opening, vouchers, self._closing)

    def _read_year(self, fields: list[str]) -> None:
        if _at(fields, 1) == _THIS_YEAR:
            self._years.append((_day(_at(fields, 2)), _day(_at(fields, 3))))

    def _read_account(self, fields: list[str]) -> None:
        number = _at(fields, 1)
        # Others cannot be booked on here. That is only a problem if they are used.
        if _is_possible(number):
            self._accounts[AccountNumber.parse(number)] = _at(fields, 2)

    def _read_balance(
        self,
        fields: list[str],
        balances: dict[AccountNumber, Money],
        balance_sheet: bool = True,
    ) -> bool:
        """Whether it was a balance of this year."""
        if _at(fields, 1) != _THIS_YEAR:
            return False
        number, amount = _at(fields, 2), _amount(_at(fields, 3))
        fits = (
            _is_possible(number) and AccountNumber.parse(number).is_balance_sheet() == balance_sheet
        )
        if amount == _ZERO and not fits:
            return True  # Nothing is on it, so it does not matter where it belongs.
        account = _account(number)
        if not fits:
            raise ValueError(f"{fields[0]} stämmer inte med kontoklassen för {number}")
        if account in balances:
            raise ValueError(f"{fields[0]} för konto {number} står två gånger")
        balances[account] = amount
        return True

    def _read_in_voucher(self, voucher: _OpenVoucher, line: str) -> None:
        if not voucher.has_begun:
            if line != "{":
                raise ValueError(f"verifikation {voucher.number} saknar rader")
            voucher.has_begun = True
            return
        if line == "}":
            self._vouchers.append(
                SieVoucher(
                    voucher.number, voucher.booking_date, voucher.description, tuple(voucher.rows)
                )
            )
            self._open = self._added = None
            return
        label, *fields = _fields(line)
        added, self._added = self._added, None
        match label.upper():
            case "#BTRANS":
                return  # A row that was struck.
            case "#RTRANS":
                self._added = fields
            case "#TRANS":
                if added is not None and _is_copy(fields, added):
                    return  # The copy for programs that do not know of added rows.
            case _:
                raise ValueError(f"{label} hör inte hemma i en verifikation")
        voucher.rows.append(_row(fields))


def _voucher(fields: list[str]) -> _OpenVoucher:
    series, number, day = _at(fields, 1), _at(fields, 2), _day(_at(fields, 3))
    if not re.fullmatch(r"[0-9]+", number):
        raise ValueError(f"en verifikation i serie {series} saknar nummer")
    description = fields[4] if len(fields) > 4 else ""
    return _OpenVoucher(VoucherNumber(series, int(number)), day, description, [])


def _is_copy(fields: list[str], added: list[str]) -> bool:
    """Whether they are the same row. Fortnox signs the added row, but not its copy."""
    return fields[:_SIGNATURE] == added[:_SIGNATURE]


def _row(fields: list[str]) -> VoucherRow:
    account, amount = _account(_at(fields, 0)), _amount(_at(fields, 2))
    text = fields[4] if len(fields) > 4 else ""
    debit, credit = (amount, _ZERO) if amount > _ZERO else (_ZERO, -amount)
    return VoucherRow(account, debit, credit, text or None)


def _fields(line: str) -> list[str]:
    return list(_split(line))


def _split(line: str) -> Iterator[str]:
    position = 0
    while position < len(line):
        found = _FIELD.match(line, position)
        if found is None:
            raise ValueError("raden går inte att dela upp i fält")
        quoted = found["quoted"]
        if quoted is not None:
            yield quoted.replace('\\"', '"')
        else:
            yield found["objects"] or found["plain"]
        position = found.end()


def _at(fields: list[str], place: int) -> str:
    if place >= len(fields):
        raise ValueError("raden är för kort")
    return fields[place]


def _is_possible(number: str) -> bool:
    return _ACCOUNT.fullmatch(number) is not None and "1000" <= number <= "8999"


def _account(number: str) -> AccountNumber:
    try:
        return AccountNumber.parse(number)
    except ValueError:
        raise ValueError(f"konto {number} finns inte i klass 1–8") from None


def _amount(text: str) -> Money:
    if not _AMOUNT.fullmatch(text):
        raise ValueError(f"{text} är inget belopp")
    return Money.from_decimal(Decimal(text))


def _day(text: str) -> date:
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError:
        raise ValueError(f"{text} är ingen dag") from None
