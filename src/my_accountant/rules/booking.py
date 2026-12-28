"""The latest day an event may be booked (BFL 5 kap. 2 §, BFNAR 2013:2 chapter 3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear
from my_accountant.rules.holidays import is_holiday
from my_accountant.rules.package import Rule, RuleError, RuleErrorCode, RulePackage

_DAY = timedelta(days=1)
_SATURDAY = 6
# BFNAR 2013:2 p. 3.2 says "några dagar". Four is our reading: it covers an ordinary
# weekend but not all of Easter. It is not a parameter in the law.
_A_FEW_DAYS = 4

_TIMING = "R-BFL-01"
_DEFERRAL = "R-BFL-02"
_CASH_METHOD = "R-BFL-03"


class AccountingMethod(StrEnum):
    CASH = "CASH"
    """Kontantmetoden: booked when paid."""
    ACCRUAL = "ACCRUAL"
    """Faktureringsmetoden: booked when invoiced."""


class Deferral(StrEnum):
    """How long the business has chosen to defer its bookkeeping."""

    NONE = "NONE"
    MONTH = "MONTH"
    QUARTER = "QUARTER"
    YEAR = "YEAR"


@dataclass(frozen=True, slots=True)
class BookingEvent:
    date: date
    paid_on: date | None
    is_cash: bool
    """Notes, coins and received cheques. A bank transfer is not cash (p. 1.9)."""


@dataclass(frozen=True, slots=True)
class BookingTerms:
    """What decides the deadline. The figures are normal ones per twelve months: the
    caller adjusts them for a shorter or longer financial year (p. 1.7 and 3.8)."""

    method: AccountingMethod
    deferral: Deferral
    net_turnover: Money
    financial_year: FinancialYear
    """The year of the event or, with the cash method, of the payment."""
    voucher_count: int | None = None
    event_count: int | None = None


@dataclass(frozen=True, slots=True)
class BookingDeadline:
    day: date | None
    """None when the law has no fixed day, or none yet."""
    rule_id: str
    package_version: str


def latest_booking_day(
    event: BookingEvent, terms: BookingTerms, rules: RulePackage
) -> BookingDeadline:
    """The latest day to book the event. It is not moved when it is a holiday."""

    def answer(day: date | None, rule_id: str) -> BookingDeadline:
        return BookingDeadline(day, rules.rule(rule_id).id, rules.version)

    if event.is_cash:
        return answer(_after_cash(event.date), _TIMING)

    counted_from = event.paid_on if terms.method == AccountingMethod.CASH else event.date
    if counted_from is None:
        return answer(None, _CASH_METHOD)
    if terms.deferral == Deferral.NONE:
        return answer(None, _TIMING)
    return answer(_deferred(counted_from, terms, rules.rule(_DEFERRAL)), _DEFERRAL)


def _after_cash(day: date) -> date:
    working_day = day + _DAY
    while working_day.isoweekday() == _SATURDAY or is_holiday(working_day):
        working_day += _DAY
    return working_day if (working_day - day).days <= _A_FEW_DAYS else day + _DAY


def _deferred(day: date, terms: BookingTerms, rule: Rule) -> date:
    year = terms.financial_year
    if not year.start <= day <= year.end:
        raise ValueError(f"{day} ligger utanför räkenskapsåret {year.start}–{year.end}")
    if not _is_allowed(terms, rule):
        raise RuleError(
            RuleErrorCode.DEFERRAL_NOT_ALLOWED,
            f"bolaget är för stort, eller saknar uppgifter, för senareläggningen {terms.deferral}",
        )
    if terms.deferral == Deferral.YEAR:
        return year.end + timedelta(days=rule.integer("årsfrist"))
    if terms.deferral == Deferral.QUARTER:
        last_month, days = (day.month + 2) // 3 * 3, rule.integer("kvartalsfrist")
    else:
        last_month, days = day.month, rule.integer("månadsfrist")
    # A calendar month or quarter, cut off where the financial year ends.
    return min(_month_end(day.year, last_month), year.end) + timedelta(days=days)


def _is_allowed(terms: BookingTerms, rule: Rule) -> bool:
    if terms.deferral == Deferral.QUARTER:
        return terms.net_turnover <= rule.money("kvartalsfrist_högst_nettoomsättning")
    if terms.deferral == Deferral.YEAR:
        return (
            terms.net_turnover <= rule.money("årsfrist_högst_nettoomsättning")
            and terms.voucher_count is not None
            and terms.voucher_count <= rule.integer("årsfrist_högst_verifikationer")
            and terms.event_count is not None
            and terms.event_count <= rule.integer("årsfrist_högst_affärshändelser")
        )
    return True


def _month_end(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1) - _DAY
