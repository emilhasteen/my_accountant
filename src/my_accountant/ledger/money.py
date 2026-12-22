"""Amounts in SEK, held as a whole number of öre."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

_ORE = Decimal("0.01")
_SWEDISH_AMOUNT = re.compile(r"-?([0-9]+|[0-9]{1,3}( [0-9]{3})+)(,[0-9]{1,2})?")


@dataclass(frozen=True, order=True, slots=True)
class Money:
    """An exact amount in SEK. Add many with ``sum(amounts, Money(0))``."""

    ore: int

    def __post_init__(self) -> None:
        # The annotation does not stop a float at runtime, and floats are never exact.
        if type(self.ore) is not int:
            raise TypeError(f"Money takes whole öre as int, not {type(self.ore).__name__}")

    @classmethod
    def parse(cls, text: str) -> Money:
        """Read a Swedish amount such as ``12,50`` or ``-1 234,50``."""
        if _SWEDISH_AMOUNT.fullmatch(text) is None:
            raise ValueError(f"Not a Swedish amount: {text!r}")
        return cls.from_decimal(Decimal(text.replace(" ", "").replace(",", ".")))

    @classmethod
    def from_decimal(cls, value: Decimal, *, rounding: str = ROUND_HALF_UP) -> Money:
        """Convert kronor to öre. ``rounding`` is a rounding mode from ``decimal``;
        the default rounds half an öre away from zero."""
        if not isinstance(value, Decimal):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise TypeError(f"Money.from_decimal takes a Decimal, not {type(value).__name__}")
        return cls(int(value.quantize(_ORE, rounding=rounding).scaleb(2)))

    def __add__(self, other: Money) -> Money:
        if not isinstance(other, Money):  # pyright: ignore[reportUnnecessaryIsInstance]
            return NotImplemented
        return Money(self.ore + other.ore)

    def __sub__(self, other: Money) -> Money:
        if not isinstance(other, Money):  # pyright: ignore[reportUnnecessaryIsInstance]
            return NotImplemented
        return Money(self.ore - other.ore)

    def __neg__(self) -> Money:
        return Money(-self.ore)

    def __str__(self) -> str:
        kronor, ore = divmod(abs(self.ore), 100)
        sign = "-" if self.ore < 0 else ""
        return f"{sign}{kronor:,}".replace(",", " ") + f",{ore:02d}"
