"""Tests for the voucher numbers that Fortnox assigns."""

from __future__ import annotations

import pytest

from my_accountant.db.numbers import VoucherNumber


@pytest.mark.parametrize(
    ("text", "series", "number"),
    [("A12", "A", 12), ("L5", "L", 5), (" d4 ", "D", 4), ("LB103", "LB", 103)],
)
def test_a_number_is_a_series_and_a_running_number(text: str, series: str, number: int) -> None:
    parsed = VoucherNumber.parse(text)
    assert parsed == VoucherNumber(series, number)
    assert str(parsed) == f"{series}{number}"


@pytest.mark.parametrize("text", ["", "A", "12", "A0", "A 1 2", "A-3x"])
def test_text_that_is_not_a_voucher_number_is_rejected(text: str) -> None:
    with pytest.raises(ValueError):
        VoucherNumber.parse(text)
