"""Voucher numbers. Fortnox assigns them; the application never does (ADR 0009)."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True, order=True)
class VoucherNumber:
    """A series and a running number, unique within a tenant's financial year."""

    series: str
    number: int

    def __post_init__(self) -> None:
        if not self.series.strip() or self.number < 1:
            raise ValueError(f"inget verifikationsnummer: {self.series!r}, {self.number}")

    @classmethod
    def parse(cls, text: str) -> VoucherNumber:
        """Read a number as people write it, for example ``A12``."""
        match = re.fullmatch(r"([A-ZÅÄÖ]+)([0-9]+)", text.strip().upper())
        if match is None:
            raise ValueError(f"inget verifikationsnummer: {text!r}")
        return cls(match[1], int(match[2]))

    def __str__(self) -> str:
        return f"{self.series}{self.number}"
