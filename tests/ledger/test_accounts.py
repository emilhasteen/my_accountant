"""Acceptance and property tests for account numbers, bound to specs/karna/konton.feature."""

from __future__ import annotations

from dataclasses import FrozenInstanceError, dataclass

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.accounts import AccountClass, AccountNumber

scenarios("karna/konton.feature")

valid_numbers = st.integers(min_value=1000, max_value=8999)
invalid_numbers = st.integers(max_value=999) | st.integers(min_value=9000)


@dataclass
class Ctx:
    text: str = ""
    account: AccountNumber | None = None
    error: ValueError | None = None

    def parsed(self) -> AccountNumber:
        assert self.account is not None, self.error
        return self.account


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


# --- Scenarios ---


@given(parsers.parse('kontonumret "{text}"'))
def _(ctx: Ctx, text: str) -> None:
    ctx.text = text


@when("det tolkas")
def _(ctx: Ctx) -> None:
    try:
        ctx.account = AccountNumber.parse(ctx.text)
    except ValueError as err:
        ctx.error = err


@then(parsers.parse("är kontoklassen {number:d} och kontot hör till balansräkningen"))
def _(ctx: Ctx, number: int) -> None:
    account = ctx.parsed()
    assert account.account_class == AccountClass(number)
    assert account.is_balance_sheet()
    assert not account.is_income_statement()


@then("hör kontot till resultaträkningen")
def _(ctx: Ctx) -> None:
    account = ctx.parsed()
    assert account.is_income_statement()
    assert not account.is_balance_sheet()


@then("avvisas det")
def _(ctx: Ctx) -> None:
    assert ctx.account is None
    assert ctx.error is not None


# --- Invariants ---


@for_all(valid_numbers)
def test_every_number_in_range_gets_the_class_of_its_first_digit(number: int) -> None:
    account = AccountNumber(number)
    assert account.value == number
    assert account.account_class == AccountClass(int(str(number)[0]))
    assert account.is_balance_sheet() == (number < 3000)
    assert account.is_income_statement() == (number >= 3000)


@for_all(invalid_numbers)
def test_every_number_out_of_range_is_rejected(number: int) -> None:
    with pytest.raises(ValueError):
        AccountNumber(number)


@for_all(valid_numbers)
def test_parsing_and_constructing_agree(number: int) -> None:
    assert AccountNumber.parse(str(number)) == AccountNumber(number)


# --- Interface details from the spec ---


def test_account_number_is_immutable() -> None:
    with pytest.raises(FrozenInstanceError):
        AccountNumber(1930).value = 1940  # type: ignore[misc]


def test_classes_have_swedish_names() -> None:
    assert [c.label for c in AccountClass] == [
        "Tillgångar",
        "Eget kapital och skulder",
        "Rörelsens inkomster",
        "Kostnader",
        "Kostnader",
        "Kostnader",
        "Kostnader",
        "Finansiella poster m.m.",
    ]
