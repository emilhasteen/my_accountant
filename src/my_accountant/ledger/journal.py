"""The append-only journal. Entries are never changed or removed (BFL 5 kap. 5 §)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.correction import CorrectionKind, CorrectionVoucher
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import Voucher


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """A registered voucher. The id is only unique within its journal."""

    id: str
    voucher: Voucher


class Journal:
    """Vouchers in registration order."""

    def __init__(self) -> None:
        self._entries: list[JournalEntry] = []

    def __iter__(self) -> Iterator[JournalEntry]:
        return iter(tuple(self._entries))

    def append(self, voucher: Voucher) -> JournalEntry:
        """Register a voucher, or raise ValueError if it is a correction that does not fit."""
        if isinstance(voucher, CorrectionVoucher):
            self._check_correction(voucher)
        entry = JournalEntry(f"V{len(self._entries) + 1}", voucher)
        self._entries.append(entry)
        return entry

    def corrections_of(self, entry_id: str) -> tuple[JournalEntry, ...]:
        """The entries that correct the given one, in registration order."""
        return tuple(entry for entry, _ in self._corrections(entry_id))

    def balances(self) -> dict[AccountNumber, Money]:
        """Debit minus credit for every account that has a posting."""
        totals: dict[AccountNumber, Money] = {}
        for entry in self._entries:
            for row in entry.voucher.rows:
                total = totals.get(row.account, Money(0))
                totals[row.account] = total + row.debit - row.credit
        return totals

    def _corrections(self, entry_id: str) -> Iterator[tuple[JournalEntry, CorrectionVoucher]]:
        for entry in self._entries:
            voucher = entry.voucher
            if isinstance(voucher, CorrectionVoucher) and voucher.corrects == entry_id:
                yield entry, voucher

    def _check_correction(self, voucher: CorrectionVoucher) -> None:
        original = voucher.corrects
        if all(entry.id != original for entry in self._entries):
            raise ValueError(f"{original} finns inte i journalen")
        # Either mistake would count the same amount twice in the balances.
        earlier = {correction.kind for _, correction in self._corrections(original)}
        if voucher.kind in earlier:
            raise ValueError(f"{original} är redan rättad")
        if voucher.kind == CorrectionKind.REPLACEMENT and CorrectionKind.REVERSAL not in earlier:
            raise ValueError(f"{original} måste omvändas innan den ersätts")
