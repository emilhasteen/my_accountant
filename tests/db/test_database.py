"""Acceptance and property tests for the database, bound to specs/data/schema.feature."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from conftest import Database
from hypothesis import given as for_all
from hypothesis import settings
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from my_accountant.db.copy import FetchedVoucher, LedgerCopy, Snapshot
from my_accountant.db.numbers import VoucherNumber
from my_accountant.db.outbox import NotBookable, Outbox, OutboxEntry
from my_accountant.db.session import tenant_session
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.correction import CorrectionDetails, reverse
from my_accountant.ledger.journal import Journal
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, PeriodErrorCode, YearDeviation
from my_accountant.ledger.voucher import Voucher, VoucherRow

scenarios("data/schema.feature")

ZERO = Money(0)
POSTAGE = AccountNumber(6250)
BANK = AccountNumber(1930)
NOON = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def calendar_year(year: int) -> FinancialYear:
    return FinancialYear(date(year, 1, 1), date(year, 12, 31), CompanyForm.AB)


Y2025, Y2026 = calendar_year(2025), calendar_year(2026)
YEARS = (Y2025, Y2026)


def rows_of(ore: int) -> tuple[VoucherRow, ...]:
    return (VoucherRow(POSTAGE, Money(ore), ZERO), VoucherRow(BANK, ZERO, Money(ore)))


def fetched(number: str, year: FinancialYear = Y2026, description: str = "Porto") -> FetchedVoucher:
    return FetchedVoucher(
        financial_year=year,
        number=VoucherNumber.parse(number),
        booking_date=year.start + timedelta(days=40),
        description=description,
        rows=rows_of(50000),
    )


def approved(ore: int = 50000, booking_date: date = date(2026, 3, 14)) -> Voucher:
    return Voucher(
        event_date=date(2026, 3, 13),
        booking_date=booking_date,
        description="Porto",
        counterparty="Postbolaget AB",
        source_document_ids=("U-1", "U-2"),
        rows=rows_of(ore),
    )


def snapshot(
    *vouchers: FetchedVoucher,
    locked_through: date | None = None,
    years: tuple[FinancialYear, ...] = YEARS,
    complete: bool = False,
) -> Snapshot:
    return Snapshot(years, locked_through, vouchers, fetched_at=NOON, complete=complete)


@dataclass
class Ctx:
    db: Database
    tenant: UUID
    voucher: Voucher = field(default_factory=approved)
    booked: FetchedVoucher = field(default_factory=lambda: fetched("A1"))
    entry: OutboxEntry | None = None
    refused: list[Exception] = field(default_factory=lambda: [])
    found: list[FetchedVoucher | None] = field(default_factory=lambda: [])
    before: list[FetchedVoucher] = field(default_factory=lambda: [])
    seen: list[object] = field(default_factory=lambda: [])

    def fetch(self, *vouchers: FetchedVoucher, locked_through: date | None = None) -> None:
        self.save(snapshot(*vouchers, locked_through=locked_through))

    def save(self, found: Snapshot) -> None:
        with tenant_session(self.db.sync, self.tenant) as conn:
            LedgerCopy(conn).save(found)

    def read[T](self, question: Callable[[LedgerCopy], T], tenant: UUID | None = None) -> T:
        with tenant_session(self.db.app, tenant or self.tenant) as conn:
            return question(LedgerCopy(conn))

    def queue(self, voucher: Voucher) -> OutboxEntry:
        with tenant_session(self.db.app, self.tenant) as conn:
            return Outbox(conn).queue(voucher, approved_by="Emil")

    def confirm(self, entry: OutboxEntry, number: str) -> None:
        with tenant_session(self.db.app, self.tenant) as conn:
            Outbox(conn).confirm(entry.id, VoucherNumber.parse(number))

    def pending(self) -> list[OutboxEntry]:
        with tenant_session(self.db.app, self.tenant) as conn:
            return list(Outbox(conn).pending())


@pytest.fixture
def ctx(db: Database) -> Ctx:
    return Ctx(db, db.new_tenant())


# --- Scenarios ---


@given(parsers.re(r'verifikationen "(?P<number>\w+)" i kopian$'))
@given(parsers.re(r'verifikationen "(?P<number>\w+)" för tenant A$'))
def _(ctx: Ctx, number: str) -> None:
    ctx.fetch(fetched(number))


@given(parsers.re(r'verifikationen "(?P<number>\w+)" med texten "(?P<description>\w+)" i kopian'))
def _(ctx: Ctx, number: str, description: str) -> None:
    ctx.fetch(fetched(number, description=description))


@given('verifikationerna "A12", "L5" och "D4" i kopian')
def _(ctx: Ctx) -> None:
    ctx.fetch(fetched("A12"), fetched("L5"), fetched("D4"))
    ctx.before = ctx.read(lambda copy: list(copy.vouchers(Y2026)))
    assert len(ctx.before) == 3


@given('"A12" från 2025, "A12" från 2026 och "D12" från 2026 i kopian')
def _(ctx: Ctx) -> None:
    ctx.fetch(fetched("A12", Y2025), fetched("A12", Y2026), fetched("D12", Y2026))


@given(parsers.parse('en godkänd verifikation på "{amount}"'))
def _(ctx: Ctx, amount: str) -> None:
    ctx.fetch(fetched("A1"))
    ctx.voucher = approved(Money.parse(amount).ore)


@given("en köad verifikation")
def _(ctx: Ctx) -> None:
    ctx.fetch()
    ctx.entry = ctx.queue(ctx.voucher)


@given(parsers.parse('verifikationen "{number}" utan motpart som bokförts i Fortnox'))
def _(ctx: Ctx, number: str) -> None:
    ctx.booked = fetched(number)  # A fetched voucher has no field for a counterparty.


@given(parsers.parse('att Fortnox är låst till och med "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    ctx.fetch(locked_through=date.fromisoformat(day))


CHANGES_TO_THE_COPY = [
    "INSERT INTO vouchers SELECT * FROM vouchers",
    "UPDATE vouchers SET description = 'Annat'",
    "DELETE FROM vouchers",
    "INSERT INTO voucher_rows SELECT * FROM voucher_rows",
    "UPDATE voucher_rows SET debit_ore = 0",
    "DELETE FROM voucher_rows",
    "UPDATE ledger_state SET locked_through = NULL",
    "UPDATE financial_years SET end_date = start_date",
    "TRUNCATE vouchers CASCADE",
]


@when("appens roll försöker lägga till, ändra eller ta bort verifikationer i kopian")
def _(ctx: Ctx) -> None:
    for statement in CHANGES_TO_THE_COPY:
        with pytest.raises(ProgrammingError) as caught, tenant_session(ctx.db.app, ctx.tenant) as c:
            c.execute(text(statement))
        ctx.refused.append(caught.value)


@when("den köas till Fortnox")
def _(ctx: Ctx) -> None:
    ctx.seen = [ctx.read(lambda copy: copy.balances(Y2026))]
    ctx.entry = ctx.queue(ctx.voucher)


@when(parsers.parse('Fortnox har tagit emot den som "{number}" och den har hämtats'))
def _(ctx: Ctx, number: str) -> None:
    assert ctx.entry is not None
    ctx.confirm(ctx.entry, number)
    [waiting] = ctx.pending()
    assert waiting.number == VoucherNumber.parse(number)
    ctx.fetch(fetched(number))


@when("den hämtas")
def _(ctx: Ctx) -> None:
    ctx.fetch(ctx.booked)


@when("samma verifikationer hämtas igen")
def _(ctx: Ctx) -> None:
    ctx.fetch(fetched("A12"), fetched("L5"), fetched("D4"))


@when(parsers.parse('den hämtas med texten "{description}"'))
def _(ctx: Ctx, description: str) -> None:
    ctx.fetch(fetched("A12", description=description))


@when("de söks på räkenskapsår och nummer")
def _(ctx: Ctx) -> None:
    for year, number in ((Y2025, "A12"), (Y2026, "A12"), (Y2026, "D12")):
        wanted = VoucherNumber.parse(number)
        found = ctx.read(lambda copy, y=year, n=wanted: copy.find(y, n))
        assert found is not None
        assert (found.financial_year, found.number) == (year, wanted)
        ctx.found.append(found)


@when(parsers.parse('en verifikation med bokföringsdag "{day}" ska köas'))
def _(ctx: Ctx, day: str) -> None:
    with pytest.raises(NotBookable) as caught:
        ctx.queue(approved(booking_date=date.fromisoformat(day)))
    assert caught.value.error.code == PeriodErrorCode.PERIOD_LOCKED
    assert caught.value.error.next_open_day == date(2026, 2, 1)


@when("tenant B läser sin kopia")
def _(ctx: Ctx) -> None:
    other = ctx.db.new_tenant()
    number = VoucherNumber.parse("A12")
    ctx.found = [ctx.read(lambda copy: copy.find(Y2026, number), other)]
    ctx.seen = list(ctx.read(lambda copy: copy.vouchers(Y2026), other))


TENANT_TABLES = [
    "tenants",
    "ledger_state",
    "financial_years",
    "vouchers",
    "voucher_rows",
    "current_vouchers",
    "outbox",
    "outbox_rows",
    "outbox_receipts",
]


@when("verifikationerna läses utan att bolag är angivet")
def _(ctx: Ctx) -> None:
    ctx.confirm(ctx.queue(approved()), "A13")
    for role in (ctx.db.app, ctx.db.sync):
        with role.connect() as conn:
            for table in TENANT_TABLES:
                ctx.seen += conn.execute(text(f"SELECT 1 FROM {table}")).all()


@then("nekar databasen")
def _(ctx: Ctx) -> None:
    assert len(ctx.refused) == len(CHANGES_TO_THE_COPY)
    assert all("permission denied" in str(error) for error in ctx.refused)


@then("finns den i kön utan nummer")
def _(ctx: Ctx) -> None:
    [entry] = ctx.pending()
    assert entry == ctx.entry
    assert entry.voucher == ctx.voucher
    assert entry.approved_by == "Emil"
    assert entry.number is None


@then("är kopians saldon oförändrade")
def _(ctx: Ctx) -> None:
    assert [ctx.read(lambda copy: copy.balances(Y2026))] == ctx.seen


@then(parsers.parse('går den att hitta på "{number}" i sitt räkenskapsår'))
def _(ctx: Ctx, number: str) -> None:
    wanted = VoucherNumber.parse(number)
    assert ctx.read(lambda copy: copy.find(Y2026, wanted)) == fetched(number)
    assert ctx.read(lambda copy: copy.find(Y2025, wanted)) is None


@then("är kön tom")
def _(ctx: Ctx) -> None:
    assert ctx.pending() == []


@then(parsers.parse('går den att hitta på "{number}" och ingår i saldona'))
def _(ctx: Ctx, number: str) -> None:
    wanted = VoucherNumber.parse(number)
    assert ctx.read(lambda copy: copy.find(Y2026, wanted)) == fetched(number)
    expected = {POSTAGE: Money(50000), BANK: Money(-50000)}
    assert ctx.read(lambda copy: copy.balances(Y2026)) == expected


@then("är kopian oförändrad")
def _(ctx: Ctx) -> None:
    assert ctx.read(lambda copy: list(copy.vouchers(Y2026))) == ctx.before
    for voucher in ctx.before:
        history = ctx.read(lambda copy, n=voucher.number: list(copy.history(Y2026, n)))
        assert history == [voucher]


@then(parsers.parse('har "{number}" texten "{description}"'))
def _(ctx: Ctx, number: str, description: str) -> None:
    wanted = VoucherNumber.parse(number)
    found = ctx.read(lambda copy: copy.find(Y2026, wanted))
    assert found is not None and found.description == description
    assert ctx.read(lambda copy: list(copy.vouchers(Y2026))) == [found]


@then("finns den tidigare versionen i historiken")
def _(ctx: Ctx) -> None:
    number = VoucherNumber.parse("A12")
    history = ctx.read(lambda copy: list(copy.history(Y2026, number)))
    assert [voucher.description for voucher in history] == ["Porto", "Frakt"]


@then("hittas tre olika verifikationer")
def _(ctx: Ctx) -> None:
    assert len(set(ctx.found)) == 3


@then("avvisas den och kön är tom")
def _(ctx: Ctx) -> None:
    assert ctx.pending() == []


@then("är den tom")
@then("syns inga rader")
def _(ctx: Ctx) -> None:
    assert ctx.seen == []
    assert ctx.found in ([], [None])


# --- Invariants ---

amounts = st.integers(min_value=1, max_value=10**13)
texts = st.text(st.characters(exclude_categories=("Cs",), exclude_characters="\0"), max_size=20)


@st.composite
def fetched_vouchers(draw: st.DrawFn) -> FetchedVoucher:
    year = draw(st.sampled_from(YEARS))
    accounts = st.integers(min_value=1000, max_value=8999).map(AccountNumber)
    rows: list[VoucherRow] = []
    for ore in draw(st.lists(amounts, min_size=1, max_size=3)):
        note = draw(st.none() | texts)
        rows.append(VoucherRow(draw(accounts), Money(ore), ZERO, note))
        rows.append(VoucherRow(draw(accounts), ZERO, Money(ore)))
    return FetchedVoucher(
        financial_year=year,
        number=VoucherNumber(draw(st.sampled_from("ADL")), draw(st.integers(1, 9999))),
        booking_date=draw(st.dates(year.start, year.end)),
        description=draw(texts),
        rows=tuple(rows),
    )


@settings(max_examples=25, deadline=None)
@for_all(st.lists(fetched_vouchers(), max_size=5, unique_by=lambda v: (v.financial_year, v.number)))
def test_fetched_vouchers_survive_the_database_and_a_second_fetch(
    db: Database, vouchers: list[FetchedVoucher]
) -> None:
    ctx = Ctx(db, db.new_tenant())
    for _ in range(2):
        ctx.fetch(*vouchers)
        for year in YEARS:
            expected = sorted(
                (v for v in vouchers if v.financial_year == year), key=lambda v: v.number
            )
            assert ctx.read(lambda copy, y=year: list(copy.vouchers(y))) == expected
            totals: dict[AccountNumber, Money] = {}
            for row in (row for voucher in expected for row in voucher.rows):
                totals[row.account] = totals.get(row.account, ZERO) + row.debit - row.credit
            assert ctx.read(lambda copy, y=year: copy.balances(y)) == totals
    for v in vouchers:
        assert ctx.read(lambda c, v=v: list(c.history(v.financial_year, v.number))) == [v]


# --- Rules from the spec without a scenario ---


def test_a_fetched_voucher_that_does_not_balance_is_rejected() -> None:
    with pytest.raises(ValueError):
        replace(fetched("A12"), rows=rows_of(100)[:1])


def test_a_fetched_voucher_is_booked_within_its_financial_year() -> None:
    with pytest.raises(ValueError):
        snapshot(replace(fetched("A12"), booking_date=date(2025, 12, 31)))


def test_a_fetched_voucher_belongs_to_a_fetched_year() -> None:
    with pytest.raises(ValueError):
        snapshot(fetched("A12"), years=(Y2025,))


def test_a_year_that_was_shortened_in_fortnox_can_still_be_fetched(ctx: Ctx) -> None:
    late = replace(fetched("A12"), booking_date=date(2026, 11, 1))
    ctx.fetch(late)
    shorter = replace(Y2026, end=date(2026, 6, 30), deviation=YearDeviation.CHANGED)
    moved = replace(late, financial_year=shorter, booking_date=date(2026, 6, 1))
    ctx.save(snapshot(moved, years=(Y2025, shorter)))
    assert ctx.read(lambda copy: list(copy.vouchers(shorter))) == [moved]


MERGED_YEARS = (
    replace(Y2025, end=date(2026, 6, 30), deviation=YearDeviation.CHANGED),
    FinancialYear(date(2026, 7, 1), date(2027, 6, 30), CompanyForm.AB),
)


def test_a_year_that_is_gone_from_fortnox_is_gone_from_the_copy(ctx: Ctx) -> None:
    ctx.fetch(fetched("A12"))
    ctx.save(snapshot(years=MERGED_YEARS))
    number = VoucherNumber.parse("A12")
    assert ctx.read(lambda copy: copy.financial_years()) == MERGED_YEARS
    assert ctx.read(lambda copy: list(copy.vouchers(Y2026))) == []
    assert ctx.read(lambda copy: copy.find(Y2026, number)) is None
    assert ctx.read(lambda copy: copy.balances(Y2026)) == {}
    ctx.fetch()
    assert ctx.read(lambda copy: copy.financial_years()) == YEARS
    assert ctx.read(lambda copy: list(copy.vouchers(Y2026))) == []


def test_the_queue_follows_a_change_of_financial_years(ctx: Ctx) -> None:
    ctx.save(
        snapshot(replace(fetched("A12", Y2025), financial_year=MERGED_YEARS[0]), years=MERGED_YEARS)
    )
    entry = ctx.queue(approved(booking_date=date(2026, 3, 14)))
    ctx.fetch(fetched("A12", Y2025))
    ctx.confirm(entry, "A12")
    assert [waiting.id for waiting in ctx.pending()] == [entry.id]
    ctx.fetch(fetched("A12", Y2026))
    assert ctx.pending() == []


def test_a_number_that_fortnox_uses_again_waits_for_its_own_fetch(ctx: Ctx) -> None:
    ctx.fetch()
    first = ctx.queue(approved())
    ctx.confirm(first, "A12")
    ctx.fetch(fetched("A12"))
    ctx.save(snapshot(complete=True))
    assert ctx.pending() == []

    second = ctx.queue(approved())
    ctx.confirm(second, "A12")
    assert [waiting.id for waiting in ctx.pending()] == [second.id]
    with pytest.raises(ValueError):
        ctx.confirm(ctx.queue(approved()), "A12")
    ctx.fetch(fetched("A12", description="Frakt"))
    assert [waiting.number for waiting in ctx.pending()] == [None]


def test_a_voucher_fetched_before_its_receipt_is_not_waiting(ctx: Ctx) -> None:
    ctx.fetch()
    entry = ctx.queue(approved())
    ctx.fetch(fetched("A12"))
    ctx.confirm(entry, "A12")
    assert ctx.pending() == []


def test_the_same_number_can_be_confirmed_in_two_years(ctx: Ctx) -> None:
    ctx.fetch()
    ctx.confirm(ctx.queue(approved(booking_date=date(2025, 3, 14))), "A12")
    ctx.confirm(ctx.queue(approved(booking_date=date(2026, 3, 14))), "A12")
    assert len(ctx.pending()) == 2
    ctx.fetch(fetched("A12", Y2025))
    [waiting] = ctx.pending()
    assert waiting.voucher.booking_date.year == 2026


def test_a_complete_fetch_removes_what_is_gone_from_fortnox(ctx: Ctx) -> None:
    ctx.fetch(fetched("A12"), fetched("L5"), fetched("A12", Y2025))
    ctx.save(snapshot(fetched("L5"), complete=True))
    assert ctx.read(lambda copy: list(copy.vouchers(Y2026))) == [fetched("L5")]
    assert ctx.read(lambda copy: list(copy.vouchers(Y2025))) == []
    assert ctx.read(lambda copy: copy.balances(Y2025)) == {}
    number = VoucherNumber.parse("A12")
    assert ctx.read(lambda copy: copy.find(Y2026, number)) is None
    assert ctx.read(lambda copy: list(copy.history(Y2026, number))) == [fetched("A12")]
    ctx.fetch(fetched("A12"))
    assert ctx.read(lambda copy: copy.find(Y2026, number)) == fetched("A12")


def test_a_partial_fetch_leaves_other_vouchers_alone(ctx: Ctx) -> None:
    ctx.fetch(fetched("A12"))
    ctx.fetch(fetched("L5"))
    assert ctx.read(lambda copy: list(copy.vouchers(Y2026))) == [fetched("A12"), fetched("L5")]


@pytest.mark.parametrize("blank", ["", "  "])
def test_the_queue_requires_who_approved(ctx: Ctx, blank: str) -> None:
    ctx.fetch()
    with pytest.raises(ValueError), tenant_session(ctx.db.app, ctx.tenant) as conn:
        Outbox(conn).queue(approved(), approved_by=blank)
    assert ctx.pending() == []


def test_a_snapshot_with_the_same_number_twice_is_rejected() -> None:
    with pytest.raises(ValueError):
        snapshot(fetched("A12"), fetched("A12", description="Frakt"))


def test_a_failed_fetch_leaves_the_copy_as_it_was(ctx: Ctx) -> None:
    ctx.fetch(fetched("A12"))
    with pytest.raises(RuntimeError), tenant_session(ctx.db.sync, ctx.tenant) as conn:
        LedgerCopy(conn).save(snapshot(fetched("A12", description="Frakt"), fetched("L5")))
        raise RuntimeError("avbrott")
    assert ctx.read(lambda copy: list(copy.vouchers(Y2026))) == [fetched("A12")]


def test_the_copy_says_when_it_was_fetched_and_what_is_locked(ctx: Ctx) -> None:
    assert ctx.read(lambda copy: copy.last_fetched_at()) is None
    assert ctx.read(lambda copy: copy.locked_through()) is None
    ctx.fetch(locked_through=date(2026, 1, 31))
    assert ctx.read(lambda copy: copy.last_fetched_at()) == NOON
    assert ctx.read(lambda copy: copy.locked_through()) == date(2026, 1, 31)


def test_a_lock_that_ends_inside_a_month_is_respected(ctx: Ctx) -> None:
    ctx.fetch(locked_through=date(2026, 3, 14))
    with pytest.raises(NotBookable) as caught:
        ctx.queue(approved(booking_date=date(2026, 3, 14)))
    assert caught.value.error.next_open_day == date(2026, 3, 15)
    with pytest.raises(NotBookable) as caught:
        ctx.queue(approved(booking_date=date(2026, 2, 1)))
    assert caught.value.error.next_open_day == date(2026, 3, 15)
    ctx.queue(approved(booking_date=date(2026, 3, 15)))


def test_a_voucher_outside_the_financial_years_is_not_queued(ctx: Ctx) -> None:
    ctx.fetch()
    with pytest.raises(NotBookable) as caught:
        ctx.queue(approved(booking_date=date(2027, 1, 1)))
    assert caught.value.error.code == PeriodErrorCode.OUTSIDE_FINANCIAL_YEAR
    assert ctx.pending() == []


def test_a_correction_and_an_omitted_counterparty_survive_the_queue(ctx: Ctx) -> None:
    ctx.fetch()
    original = replace(approved(), counterparty=None, counterparty_omitted_reason="Avskrivning")
    day = date(2026, 4, 2)
    correction = reverse(Journal().append(original), CorrectionDetails("fel", "Emil", day, day))
    ctx.queue(original)
    ctx.queue(correction)
    assert [entry.voucher for entry in ctx.pending()] == [original, correction]


def test_a_queued_voucher_is_confirmed_only_once(ctx: Ctx) -> None:
    ctx.fetch()
    entry = ctx.queue(approved())
    ctx.confirm(entry, "A12")
    with pytest.raises(ValueError):
        ctx.confirm(entry, "A13")
    [waiting] = ctx.pending()
    assert waiting.number == VoucherNumber.parse("A12")


def test_two_queued_vouchers_cannot_get_the_same_number(ctx: Ctx) -> None:
    ctx.fetch()
    first, second = ctx.queue(approved()), ctx.queue(approved())
    ctx.confirm(first, "A12")
    with pytest.raises(ValueError):
        ctx.confirm(second, "A12")


@pytest.mark.parametrize("statement", ["UPDATE outbox SET approved_by = 'X'", "DELETE FROM outbox"])
def test_the_queue_keeps_its_history(ctx: Ctx, statement: str) -> None:
    with pytest.raises(ProgrammingError), tenant_session(ctx.db.app, ctx.tenant) as conn:
        conn.execute(text(statement))


def test_a_queue_is_never_shared_between_tenants(ctx: Ctx) -> None:
    ctx.fetch()
    entry = ctx.queue(approved())
    other = Ctx(ctx.db, ctx.db.new_tenant())
    assert other.pending() == []
    with pytest.raises(ValueError):
        other.confirm(entry, "A12")
    [waiting] = ctx.pending()
    assert waiting.number is None


def test_a_row_cannot_be_written_for_another_tenant(ctx: Ctx) -> None:
    other = ctx.db.new_tenant()
    statement = text("INSERT INTO ledger_state (tenant_id, fetched_at) VALUES (:t, now())")
    with (
        pytest.raises(DBAPIError, match="row-level security"),
        tenant_session(ctx.db.sync, ctx.tenant) as conn,
    ):
        conn.execute(statement, {"t": other})


def test_every_table_has_a_tenant_and_a_forced_policy(db: Database) -> None:
    with db.owner.connect() as conn:
        unprotected = conn.execute(
            text(
                "SELECT c.relname FROM pg_class c WHERE c.relkind = 'r'"
                " AND c.relnamespace = 'public'::regnamespace AND c.relname <> 'alembic_version'"
                " AND NOT (c.relrowsecurity AND c.relforcerowsecurity"
                " AND EXISTS (SELECT FROM pg_policy p WHERE p.polrelid = c.oid)"
                " AND EXISTS (SELECT FROM pg_attribute a"
                " WHERE a.attrelid = c.oid AND a.attname = 'tenant_id'))"
            )
        ).all()
    assert unprotected == []


def test_no_role_bypasses_row_level_security(db: Database) -> None:
    query = text(
        "SELECT rolname FROM pg_roles WHERE NOT rolsuper AND NOT rolbypassrls"
        " AND rolname IN ('app', 'sync', 'app_login', 'sync_login')"
    )
    with db.owner.connect() as conn:
        assert len(conn.execute(query).all()) == 4
