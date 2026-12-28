"""Acceptance and property tests for the rule engine, bound to specs/karna/regelmotor.feature.

Interface under test. Every refusal is a ``RuleError`` (a ``ValueError``) with a ``code``.

``rules.package``
    ``package_for(financial_year, packages=None)`` uses the packages that ship with the
    app unless others are given. ``load_packages(directory=None)`` reads every TOML file in
    a directory, oldest first. A rule has ``integer``, ``money`` and ``month_day`` to read a
    parameter as its type, and ``parameters`` with every value and unit. Package file::

        version = "2026.1"
        first_day = 2026-01-01

        ["R-BFL-08"]
        source = "BFL 7 kap. 2 §"
        applies_to = "AB och EF, båda bokföringsmetoderna"
        parameters."bevarandetid" = { value = 7, unit = "år" }

    A value in ``kr`` is whole kronor in the file. A ``månad-dag`` is a string, "05-12".
``rules.holidays``
    ``is_holiday(day)`` and ``next_weekday(day)``.
``rules.booking``
    ``latest_booking_day(event, terms, rules)``. The figures in ``BookingTerms`` are per
    twelve months; the caller adjusts them for a shorter or longer year (BFNAR 2013:2
    p. 1.7). A quarter is a calendar quarter, as in the example to p. 3.7 (20 May), but it
    ends no later than the financial year.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path

import pytest
from hypothesis import given as for_all
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when

from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear
from my_accountant.rules.booking import (
    AccountingMethod,
    BookingDeadline,
    BookingEvent,
    BookingTerms,
    Deferral,
    latest_booking_day,
)
from my_accountant.rules.holidays import is_holiday, next_weekday
from my_accountant.rules.package import (
    MonthDay,
    RuleError,
    RuleErrorCode,
    RulePackage,
    load_packages,
    package_for,
)

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "src" / "my_accountant" / "rules" / "packages"

scenarios("karna/regelmotor.feature")

DAY = timedelta(days=1)


def kronor(amount: int) -> Money:
    return Money(amount * 100)


def calendar_year(year: int) -> FinancialYear:
    return FinancialYear(date(year, 1, 1), date(year, 12, 31), CompanyForm.AB)


# A company that is small enough for every deferral.
SMALL = BookingTerms(
    method=AccountingMethod.ACCRUAL,
    deferral=Deferral.NONE,
    net_turnover=kronor(500_000),
    financial_year=calendar_year(2026),
    voucher_count=20,
    event_count=100,
)


def invoice(day: date, paid_on: date | None = None) -> BookingEvent:
    return BookingEvent(date=day, paid_on=paid_on, is_cash=False)


def cash(day: date) -> BookingEvent:
    return BookingEvent(date=day, paid_on=day, is_cash=True)


def deadline(event: BookingEvent, terms: BookingTerms = SMALL) -> BookingDeadline:
    return latest_booking_day(event, terms, package_for(terms.financial_year))


# --- Scenarios ---


@dataclass
class Ctx:
    event: BookingEvent = field(default_factory=lambda: invoice(date(2026, 2, 10)))
    terms: BookingTerms = SMALL
    year: FinancialYear = field(default_factory=lambda: calendar_year(2026))
    day: date | None = None
    package: RulePackage | None = None
    error: RuleError | None = None
    rule_files: Sequence[Path] = ()
    documented: dict[tuple[str, str], tuple[str, str]] = field(default_factory=lambda: {})
    packaged: dict[tuple[str, str], tuple[str, str]] = field(default_factory=lambda: {})


@pytest.fixture
def ctx() -> Ctx:
    return Ctx()


@given(parsers.parse('en kontant betalning "{day}"'))
@given(parsers.parse('en kontant betalning "{day}", dagen före långfredagen'))
def _(ctx: Ctx, day: str) -> None:
    ctx.event = cash(date.fromisoformat(day))


@given(
    parsers.parse(
        'ett bolag med faktureringsmetoden, senareläggning "{choice}", '
        "låg nettoomsättning och få verifikationer"
    )
)
def _(ctx: Ctx, choice: str) -> None:
    ctx.terms = replace(SMALL, deferral=Deferral(choice))


@given('ett bolag med nettoomsättning 3 000 001 kr och senareläggning "QUARTER"')
def _(ctx: Ctx) -> None:
    ctx.terms = replace(SMALL, deferral=Deferral.QUARTER, net_turnover=kronor(3_000_001))


@given('ett bolag med kontantmetoden och senareläggning "MONTH"')
def _(ctx: Ctx) -> None:
    ctx.terms = replace(SMALL, method=AccountingMethod.CASH, deferral=Deferral.MONTH)


@given(parsers.re(r'en leverantörsfaktura daterad "(?P<day>[\d-]+)"$'))
def _(ctx: Ctx, day: str) -> None:
    ctx.event = invoice(date.fromisoformat(day))


@given(parsers.parse('en leverantörsfaktura daterad "{day}" som betalas "{paid_on}"'))
def _(ctx: Ctx, day: str, paid_on: str) -> None:
    ctx.event = invoice(date.fromisoformat(day), date.fromisoformat(paid_on))


@when("senaste bokföringsdag beräknas")
def _(ctx: Ctx) -> None:
    try:
        ctx.day = deadline(ctx.event, ctx.terms).day
    except RuleError as error:
        ctx.error = error


@given(parsers.parse('en frist som infaller "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.day = date.fromisoformat(day)


@when("nästa vardag beräknas")
def _(ctx: Ctx) -> None:
    assert ctx.day is not None
    ctx.day = next_weekday(ctx.day)


@then(parsers.re(r'är den "(?P<day>[\d-]+)"'))
def _(ctx: Ctx, day: str) -> None:
    assert ctx.error is None
    assert ctx.day == date.fromisoformat(day)


@then(parsers.re(r'underkänns (den|det) med felet "(?P<code>\w+)"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.error is not None
    assert ctx.error.code == RuleErrorCode(code)


@given(parsers.parse("räkenskapsåret {year:d}"))
def _(ctx: Ctx, year: int) -> None:
    ctx.year = calendar_year(year)


@when("regeln för senareläggning slås upp")
def _(ctx: Ctx) -> None:
    try:
        ctx.package = package_for(ctx.year)
    except RuleError as error:
        ctx.error = error


@then(parsers.parse('kommer värdet från regelpaketet "{version}"'))
def _(ctx: Ctx, version: str) -> None:
    assert ctx.package is not None
    assert ctx.package.version == version
    assert ctx.package.rule("R-BFL-02").integer("månadsfrist") == 50


@given(parsers.parse('regelfilerna "{first}" och "{second}"'))
def _(ctx: Ctx, first: str, second: str) -> None:
    ctx.rule_files = (ROOT / first, ROOT / second)


@when("de jämförs med det senaste regelpaketet")
def _(ctx: Ctx) -> None:
    ctx.documented = {
        (rule_id, name): parameter
        for path in ctx.rule_files
        for rule_id, rule in read_rule_file(path).items()
        for name, parameter in rule.parameters.items()
    }
    ctx.packaged = {
        (rule_id, name): (as_written(parameter.value), parameter.unit)
        for rule_id, rule in load_packages()[-1].rules.items()
        for name, parameter in rule.parameters.items()
    }


@then("har varje parameter samma värde och enhet i båda")
def _(ctx: Ctx) -> None:
    assert ctx.documented
    assert ctx.packaged == ctx.documented


# --- The rule files ---


@dataclass
class DocumentedRule:
    source: str = ""
    applies_to: str = ""
    parameters: dict[str, tuple[str, str]] = field(default_factory=lambda: {})


def read_rule_file(path: Path) -> dict[str, DocumentedRule]:
    rules: dict[str, DocumentedRule] = {}
    rule = DocumentedRule()
    for line in path.read_text(encoding="utf-8").splitlines():
        if heading := re.fullmatch(r"### (R-\w+-\d+): .+", line):
            rule = rules.setdefault(heading[1], DocumentedRule())
        elif line.startswith("Källa: "):
            rule.source = line.removeprefix("Källa: ")
        elif line.startswith("Gäller: "):
            rule.applies_to = line.removeprefix("Gäller: ")
        elif parameter := re.fullmatch(r"- (\w+) = (\S+) \((.+)\)", line):
            rule.parameters[parameter[1]] = (parameter[2], parameter[3])
    return rules


def as_written(value: int | Money | MonthDay) -> str:
    """The value the way the rule files write it."""
    if isinstance(value, Money):
        assert value.ore % 100 == 0
        return str(value.ore // 100)
    if isinstance(value, MonthDay):
        return f"{value.month:02}-{value.day:02}"
    return str(value)


def test_source_and_scope_are_the_same_as_in_the_rule_files() -> None:
    documented: dict[str, DocumentedRule] = {}
    for name in ("bokforingslagen.md", "frister.md"):
        documented |= read_rule_file(ROOT / "regelverk" / name)
    for rule_id, rule in load_packages()[-1].rules.items():
        expected = documented[rule_id]
        assert (rule.source, rule.applies_to) == (expected.source, expected.applies_to), rule_id


# --- Rule packages ---


def test_parameters_are_read_as_their_type() -> None:
    package = package_for(calendar_year(2026))
    assert package.rule("R-BFL-03").money("högst_nettoomsättning") == kronor(3_000_000)
    assert package.rule("R-FRIST-01").integer("dag_januari") == 17
    assert package.rule("R-FRIST-04").month_day("senast") == MonthDay(5, 12)


def test_an_unknown_rule_is_an_error() -> None:
    with pytest.raises(RuleError) as caught:
        package_for(calendar_year(2026)).rule("R-BFL-99")
    assert caught.value.code == RuleErrorCode.UNKNOWN_RULE


@pytest.mark.parametrize("name", ["veckofrist", "kvartalsfrist_högst_nettoomsättning"])
def test_an_unknown_parameter_or_one_of_another_type_is_an_error(name: str) -> None:
    rule = package_for(calendar_year(2026)).rule("R-BFL-02")
    with pytest.raises(RuleError) as caught:
        rule.integer(name)
    assert caught.value.code == RuleErrorCode.UNKNOWN_PARAMETER


def test_the_first_day_of_the_financial_year_decides_the_package() -> None:
    broken_2025 = FinancialYear(date(2025, 7, 1), date(2026, 6, 30), CompanyForm.AB)
    broken_2026 = FinancialYear(date(2026, 7, 1), date(2027, 6, 30), CompanyForm.AB)
    with pytest.raises(RuleError) as caught:
        package_for(broken_2025)
    assert caught.value.code == RuleErrorCode.NO_RULE_PACKAGE
    assert package_for(broken_2026).first_day == date(2026, 1, 1)


def test_a_correction_replaces_the_package_and_later_law_waits_for_its_year(
    tmp_path: Path,
) -> None:
    for version, first_day in (
        ("2026.2", "2026-01-01"),
        ("2026.10", "2026-01-01"),  # newer than 2026.2: versions are not compared as text
        ("2027.1", "2027-01-01"),
    ):
        (tmp_path / f"{version}.toml").write_text(
            f'version = "{version}"\nfirst_day = {first_day}\n', encoding="utf-8"
        )
    packages = load_packages(tmp_path)
    assert [package.version for package in packages] == ["2026.2", "2026.10", "2027.1"]
    assert package_for(calendar_year(2026), packages).version == "2026.10"
    assert package_for(calendar_year(2027), packages).version == "2027.1"
    assert package_for(calendar_year(2030), packages).version == "2027.1"


def test_every_package_file_is_named_after_its_version() -> None:
    versions = {package.version for package in load_packages()}
    assert versions == {path.stem for path in PACKAGES.glob("*.toml")}


def test_the_packages_are_read_once() -> None:
    assert package_for(calendar_year(2026)) is package_for(calendar_year(2026))


# --- Holidays ---

# Lagen (1989:253) om allmänna helgdagar, except Sundays. Written out by hand.
HOLIDAYS = {
    2026: ["01-01", "01-06", "04-03", "04-06", "05-01", "05-14", "06-06", "06-20", "10-31"],
    2027: ["01-01", "01-06", "03-26", "03-29", "05-01", "05-06", "06-06", "06-26", "11-06"],
}
CHRISTMAS = ["12-25", "12-26"]


@pytest.mark.parametrize("year", HOLIDAYS)
def test_the_holidays_of_a_year(year: int) -> None:
    expected = {date.fromisoformat(f"{year}-{day}") for day in HOLIDAYS[year] + CHRISTMAS}
    days = [date(year, 1, 1) + n * DAY for n in range(365)]
    assert {day for day in days if is_holiday(day) and day.isoweekday() != 7} == {
        day for day in expected if day.isoweekday() != 7
    }
    assert all(is_holiday(day) for day in days if day.isoweekday() == 7)


@pytest.mark.parametrize(
    "easter", ["2024-03-31", "2025-04-20", "2028-04-16", "2035-03-25", "2038-04-25"]
)
def test_easter_moves(easter: str) -> None:
    sunday = date.fromisoformat(easter)
    assert is_holiday(sunday - 2 * DAY)  # långfredagen
    assert is_holiday(sunday + DAY)  # annandag påsk
    assert is_holiday(sunday + 39 * DAY)  # Kristi himmelsfärdsdag
    assert not is_holiday(sunday - 3 * DAY)
    assert not is_holiday(sunday + 2 * DAY)


@pytest.mark.parametrize(
    ("day", "weekday"),
    [
        ("2026-06-19", "2026-06-22"),  # midsommarafton
        ("2026-12-24", "2026-12-28"),  # julafton, a Thursday
        ("2026-12-31", "2027-01-04"),  # nyårsafton, a Thursday
        ("2027-04-30", "2027-04-30"),  # valborg is an ordinary weekday
    ],
)
def test_eves_count_as_holidays_only_when_a_deadline_is_moved(day: str, weekday: str) -> None:
    assert not is_holiday(date.fromisoformat(day))
    assert next_weekday(date.fromisoformat(day)) == date.fromisoformat(weekday)


@for_all(st.dates(date(2000, 1, 1), date(2099, 12, 1)))
def test_a_moved_day_is_the_first_weekday_and_never_earlier(day: date) -> None:
    def is_weekday(candidate: date) -> bool:
        eve = (candidate.month, candidate.day) in {(12, 24), (12, 31)} or (
            candidate.month == 6 and 19 <= candidate.day <= 25 and candidate.isoweekday() == 5
        )
        return candidate.isoweekday() < 6 and not is_holiday(candidate) and not eve

    moved = next_weekday(day)
    assert moved >= day
    assert is_weekday(moved)
    assert not any(is_weekday(day + n * DAY) for n in range((moved - day).days))


# --- Cash payments, BFL 5 kap. 2 § ---


@pytest.mark.parametrize(
    ("paid", "latest"),
    [
        ("2026-04-30", "2026-05-04"),  # four days, over första maj and a weekend
        ("2026-12-24", "2026-12-28"),  # four days, over Christmas
        ("2026-04-03", "2026-04-07"),  # four days, from långfredagen itself
        ("2026-04-02", "2026-04-03"),  # five days: the day after, also on a holiday
        ("2026-12-23", "2026-12-24"),  # julafton is a working day here, not a holiday
    ],
)
def test_cash_is_booked_the_next_working_day_within_four_days(paid: str, latest: str) -> None:
    result = deadline(cash(date.fromisoformat(paid)))
    assert (result.day, result.rule_id) == (date.fromisoformat(latest), "R-BFL-01")


@pytest.mark.parametrize("deferral", list(Deferral))
@pytest.mark.parametrize("method", list(AccountingMethod))
def test_a_deferral_never_applies_to_cash(deferral: Deferral, method: AccountingMethod) -> None:
    terms = replace(SMALL, deferral=deferral, method=method)
    assert deadline(cash(date(2026, 3, 11)), terms).day == date(2026, 3, 12)


# --- Other events, BFNAR 2013:2 p. 3.6–3.8 and 3.15 ---


def test_the_answer_names_its_rule_and_package() -> None:
    result = deadline(invoice(date(2026, 2, 10)), replace(SMALL, deferral=Deferral.MONTH))
    assert (result.rule_id, result.package_version) == ("R-BFL-02", "2026.1")


def test_without_a_deferral_the_law_has_no_fixed_day() -> None:
    result = deadline(invoice(date(2026, 2, 10)))
    assert (result.day, result.rule_id) == (None, "R-BFL-01")


@pytest.mark.parametrize("deferral", list(Deferral))
def test_an_unpaid_event_has_no_day_with_the_cash_method(deferral: Deferral) -> None:
    terms = replace(SMALL, method=AccountingMethod.CASH, deferral=deferral)
    result = deadline(invoice(date(2026, 2, 10)), terms)
    assert (result.day, result.rule_id) == (None, "R-BFL-03")


def test_the_payment_does_not_matter_with_the_accrual_method() -> None:
    terms = replace(SMALL, deferral=Deferral.MONTH)
    paid_later = invoice(date(2026, 2, 10), paid_on=date(2026, 3, 5))
    assert deadline(paid_later, terms).day == date(2026, 4, 19)


def test_a_deferred_day_is_not_moved_on_a_holiday() -> None:
    terms = replace(SMALL, deferral=Deferral.MONTH)
    assert deadline(invoice(date(2026, 4, 10)), terms).day == date(2026, 6, 19)  # midsommarafton
    assert deadline(invoice(date(2026, 2, 10)), terms).day == date(2026, 4, 19)  # a Sunday


@pytest.mark.parametrize(
    ("deferral", "limits"),
    [
        (Deferral.QUARTER, {"net_turnover": kronor(3_000_000)}),
        (Deferral.YEAR, {"net_turnover": kronor(1_000_000)}),
        (Deferral.YEAR, {"voucher_count": 50}),
        (Deferral.YEAR, {"event_count": 250}),
    ],
)
def test_a_limit_may_be_reached_but_not_passed(
    deferral: Deferral, limits: dict[str, Money | int]
) -> None:
    at_limit = replace(SMALL, deferral=deferral, **limits)
    assert deadline(invoice(date(2026, 2, 10)), at_limit).day is not None
    over = {
        name: Money(limit.ore + 1) if isinstance(limit, Money) else limit + 1
        for name, limit in limits.items()
    }
    refuse(replace(SMALL, deferral=deferral, **over))


@pytest.mark.parametrize("missing", ["voucher_count", "event_count"])
def test_the_year_needs_both_counts(missing: str) -> None:
    refuse(replace(SMALL, deferral=Deferral.YEAR, **{missing: None}))


def test_only_the_year_needs_the_counts_and_the_month_has_no_limit() -> None:
    terms = replace(SMALL, voucher_count=None, event_count=None)
    event = invoice(date(2026, 2, 10))
    assert deadline(event, replace(terms, deferral=Deferral.QUARTER)).day == date(2026, 5, 20)
    large = replace(terms, deferral=Deferral.MONTH, net_turnover=kronor(90_000_000))
    assert deadline(event, large).day == date(2026, 4, 19)


def refuse(terms: BookingTerms) -> None:
    with pytest.raises(RuleError) as caught:
        deadline(invoice(date(2026, 2, 10)), terms)
    assert caught.value.code == RuleErrorCode.DEFERRAL_NOT_ALLOWED


def test_a_broken_year_ends_its_last_quarter() -> None:
    year = FinancialYear(date(2026, 5, 1), date(2027, 4, 30), CompanyForm.AB)
    terms = replace(SMALL, financial_year=year, deferral=Deferral.QUARTER)
    assert deadline(invoice(date(2026, 5, 10)), terms).day == date(2026, 8, 19)
    assert deadline(invoice(date(2027, 4, 10)), terms).day == date(2027, 6, 19)


def test_a_day_outside_the_financial_year_is_refused() -> None:
    terms = replace(SMALL, method=AccountingMethod.CASH, deferral=Deferral.MONTH)
    paid_next_year = invoice(date(2026, 12, 20), paid_on=date(2027, 1, 15))
    with pytest.raises(ValueError, match="räkenskapsår"):
        deadline(paid_next_year, terms)


@for_all(st.integers(1, 12), st.integers(0, 364), st.sampled_from(AccountingMethod))
def test_a_longer_deferral_never_gives_an_earlier_day(
    start: int, offset: int, method: AccountingMethod
) -> None:
    first = date(2026, start, 1)
    last = date(2027, start, 1) - DAY
    year = FinancialYear(first, last, CompanyForm.AB)
    event = first + offset * DAY
    days = [
        deadline(
            invoice(event, paid_on=event),
            replace(SMALL, financial_year=year, method=method, deferral=deferral),
        ).day
        for deferral in (Deferral.MONTH, Deferral.QUARTER, Deferral.YEAR)
    ]
    dated = [day for day in days if day is not None]
    assert len(dated) == 3
    assert dated == sorted(dated)
    assert dated[0] > event
