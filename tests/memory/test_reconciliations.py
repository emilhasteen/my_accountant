"""Acceptance and property tests for saved reconciliations, bound to
specs/minne/avstamningar.feature.

Interface under test, in ``memory.reconciliations``:

* ``ReconciliationStore(conn, financial_years)`` in a ``tenant_session``. ``month`` is a
  ``Period``: the last month of what is reconciled.
* ``due(month)`` is the accounts to reconcile. The method comes from the company profile, and
  is only needed when there is a subledger.
* ``reconciliation(id, month)`` has ``status``, ``start``, ``end``, ``figures``, ``missing``,
  ``result`` from the core, ``groups``, ``explanation`` and ``approval``.
* ``Missing`` has ``source``, ``start``, ``end``, ``ledger_account`` and ``jump``: how much the
  balance jumps between two statements, or None when the days have no statement.
* ``pair`` answers the id for ``unpair``. The core's ``ReconciliationError`` is passed on.
* A refusal is a ``ReconciliationRefused`` (a ``ValueError``) with ``code``. Something that the
  company does not have is a ``LookupError``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from random import Random
from uuid import UUID, uuid4

import pytest
from conftest import Database
from hypothesis import given as for_all
from hypothesis import settings
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import event, text
from sqlalchemy.exc import ProgrammingError

from my_accountant.db.session import tenant_session
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.calendar import Interval
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, Period
from my_accountant.ledger.reconciliation import (
    AccountKind,
    Group,
    ReconciliationError,
    ReconciliationErrorCode,
    Row,
    Statement,
    Subledger,
    SubledgerRow,
    Unmatched,
)
from my_accountant.memory.cases import CaseBank, CaseDraft, Span
from my_accountant.memory.profile import FieldChange, ProfileError, ProfileStore, VatPeriod
from my_accountant.memory.reconciliations import (
    AccountReconciliation,
    Missing,
    ReconciliationRefused,
    ReconciliationStore,
    RefusalCode,
    Source,
    Status,
)
from my_accountant.rules.booking import AccountingMethod, Deferral

scenarios("minne/avstamningar.feature")

DAY = timedelta(days=1)
START = date(2027, 1, 1)
JANUARY, FEBRUARY = Period(2027, 1), Period(2027, 2)
YEARS = [
    FinancialYear(date(year, 1, 1), date(year, 12, 31), CompanyForm.AB) for year in (2027, 2028)
]
BANK = AccountNumber(1930)
PAYABLES = AccountNumber(2440)
TABLES = [
    "reconciliation_accounts",
    "reconciliation_account_ends",
    "reconciliation_statements",
    "reconciliation_subledgers",
    "reconciliation_groups",
    "reconciliation_ungrouped",
    "reconciliation_explanations",
    "reconciliation_decisions",
]


def kr(amount: str) -> Money:
    return Money.parse(amount)


def day(iso: str) -> date:
    return date.fromisoformat(iso)


def row(iso: str, amount: str, label: str = "") -> Row:
    return Row(day(iso), label, kr(amount))


def statement(start: str, end: str, rows: Sequence[Row] = (), opening: str = "0,00") -> Statement:
    closing = sum((r.amount for r in rows), kr(opening))
    return Statement(day(start), day(end), kr(opening), closing, tuple(rows))


def january(*rows: Row, opening: str = "0,00") -> Statement:
    return statement("2027-01-01", "2027-01-31", rows, opening)


def february(*rows: Row, opening: str = "0,00") -> Statement:
    return statement("2027-02-01", "2027-02-28", rows, opening)


def payables(iso: str, total: str) -> Subledger:
    rows = (SubledgerRow("Leverantören AB", "1001", kr(total), None),)
    return Subledger(AccountKind.PAYABLES, day(iso), kr(total), rows)


@dataclass
class Ctx:
    db: Database
    tenant: UUID
    account: str = ""
    number: AccountNumber = BANK
    seen: AccountReconciliation | None = None
    error: Exception | None = None
    due_months: list[int] = field(default_factory=lambda: [])
    listed: tuple[object, ...] | None = None

    def use[T](self, action: Callable[[ReconciliationStore], T], tenant: UUID | None = None) -> T:
        with tenant_session(self.db.app, tenant or self.tenant) as conn:
            return action(ReconciliationStore(conn, YEARS))

    def refused(self, action: Callable[[ReconciliationStore], object]) -> RefusalCode:
        with pytest.raises(ReconciliationRefused) as caught:
            self.use(action)
        return caught.value.code

    def add_account(
        self,
        kind: AccountKind = AccountKind.BANK,
        number: AccountNumber = BANK,
        interval: Interval = Interval.MONTH,
        valid_from: date = START,
    ) -> str:
        self.number = number
        self.account = self.use(
            lambda s: s.add_account(kind, "Kontot", [number], interval, valid_from, "Emil")
        ).id
        return self.account

    def bank(self, *statements: Statement) -> None:
        for each in statements:
            self.use(lambda s, e=each: s.add_bank_statement(self.account, e, "bank.pdf", "Emil"))

    def book(self, *statements: Statement) -> None:
        for each in statements:
            self.use(lambda s, e=each: s.add_book_statement(self.number, e, "bok.pdf", "Emil"))

    def get(self, month: Period = JANUARY) -> AccountReconciliation:
        return self.use(lambda s: s.reconciliation(self.account, month))

    def approve(self, month: Period = JANUARY, figures: str | None = None) -> None:
        shown = figures or self.get(month).figures
        assert shown is not None
        self.use(lambda s: s.approve(self.account, month, shown, "Emil"))

    def explain(self, month: Period = JANUARY, case_number: int | None = None) -> None:
        shown = self.get(month).figures
        assert shown is not None
        self.use(
            lambda s: s.explain(
                self.account, month, shown, "Betald i februari", "Emil", case_number
            )
        )

    def set_method(self, method: AccountingMethod) -> None:
        values: dict[str, object] = {
            "year_end_month": 12,
            "accounting_method": method,
            "vat_period": VatPeriod.QUARTER,
            "booking_deferral": Deferral.MONTH,
            "normal_turnover": Money(90_000_000),
            "is_employer": False,
            "has_preliminary_tax": False,
            "eu_trade": False,
            "large_taxpayer": False,
        }
        changes = [
            FieldChange("company_form", CompanyForm.AB),
            FieldChange("organisation_number", "556000-0001"),
            *(FieldChange(name, value, START) for name, value in values.items()),
        ]
        with tenant_session(self.db.app, self.tenant) as conn:
            store = ProfileStore(conn)
            store.approve(store.propose(changes, "Nytt bolag", "Claude").id, "Emil")

    def add_cases(self, count: int) -> None:
        source = "Utred skillnaden"
        with tenant_session(self.db.app, self.tenant) as conn:
            bank = CaseBank(conn)
            intake = bank.add_intake(source, "Emil")
            draft = CaseDraft("Skillnaden", (Span(0, len(source)),))
            bank.split(intake, [draft] * count, "Emil")

    def balanced_january(self) -> None:
        self.add_account()
        self.bank(january(row("2027-01-10", "100,00")))
        self.book(january(row("2027-01-10", "100,00")))


@pytest.fixture
def ctx(db: Database) -> Ctx:
    return Ctx(db, db.new_tenant())


# --- Scenarios ---


@given("att kontoutdraget för 1930 är inläst för januari men inte huvudboken")
def _(ctx: Ctx) -> None:
    ctx.add_account()
    ctx.bank(january(row("2027-01-10", "100,00")))


@given(
    parsers.parse('kontoutdrag för 1930 för "{first}" till "{second}" och "{third}" till "{last}"')
)
def _(ctx: Ctx, first: str, second: str, third: str, last: str) -> None:
    rows = [row(first, "100,00", "första"), row(last, "50,00", "sista")]
    ctx.add_account()
    # The last one first: the order they are read in does not matter.
    ctx.bank(statement(third, last, rows[1:], "100,00"), statement(first, second, rows[:1]))
    ctx.book(january())


@given("att det första slutar på samma saldo som det andra börjar på")
def _(ctx: Ctx) -> None:
    pass  # 100,00


@given("en godkänd avstämning av 1930 för januari")
def _(ctx: Ctx) -> None:
    ctx.balanced_january()
    ctx.approve()


@given(parsers.parse('en avstämning av 2440 för januari med avvikelsen "{difference}"'))
@given(
    parsers.parse(
        'en avstämning av 2440 för januari med avvikelsen "{difference}"'
        " och en förklaring som pekar på ärende {case:d}"
    )
)
def _(ctx: Ctx, difference: str, case: int | None = None) -> None:
    ctx.set_method(AccountingMethod.ACCRUAL)
    ctx.add_account(AccountKind.PAYABLES, PAYABLES)
    ctx.book(january(opening="-1 000,00"))
    total = str(kr("1 000,00") + kr(difference))
    ctx.use(
        lambda s: s.add_subledger(ctx.account, payables("2027-01-31", total), "lev.pdf", "Emil")
    )
    result = ctx.get().result
    assert result is not None and result.difference == kr(difference)
    if case:
        ctx.add_cases(case)
        ctx.explain(case_number=case)
        explanation = ctx.get().explanation
        assert explanation is not None and explanation.case_number == case


@given("en avstämning i tenant A")
def _(ctx: Ctx) -> None:
    ctx.balanced_january()


@given("att Emil har sett avstämningen av 1930 för januari")
def _(ctx: Ctx) -> None:
    ctx.balanced_january()
    ctx.seen = ctx.get()


@given("att ett nytt kontoutdrag har lästs in sedan dess")
@when("ett nytt kontoutdrag för januari med ett annat slutsaldo läses in")
def _(ctx: Ctx) -> None:
    ctx.bank(january(row("2027-01-10", "90,00")))


@given('ett sparkonto på 1940 som stäms av varje kvartal och avslutas "2027-05-14"')
def _(ctx: Ctx) -> None:
    ctx.add_account(number=AccountNumber(1940), interval=Interval.QUARTER)
    ctx.use(lambda s: s.end_account(ctx.account, day("2027-05-14"), "Emil"))


@given("ett bankkonto på 1930")
def _(ctx: Ctx) -> None:
    ctx.add_account()


@when("avstämningen för januari visas")
def _(ctx: Ctx) -> None:
    ctx.seen = ctx.get()


@when("samma kontoutdrag läses in en gång till")
def _(ctx: Ctx) -> None:
    ctx.bank(january(row("2027-01-10", "100,00")))


@when("Emil godkänner den")
def _(ctx: Ctx) -> None:
    try:
        ctx.approve()
    except ReconciliationRefused as err:
        ctx.error = err


@when("Emil godkänner det han såg")
def _(ctx: Ctx) -> None:
    assert ctx.seen is not None
    with pytest.raises(ReconciliationRefused) as caught:
        ctx.approve(figures=ctx.seen.figures)
    ctx.error = caught.value


@when("tenant B visar sina avstämningar")
def _(ctx: Ctx) -> None:
    other = ctx.db.new_tenant()
    ctx.listed = ctx.use(lambda s: s.accounts(), other)
    with pytest.raises(LookupError):
        ctx.use(lambda s: s.reconciliation(ctx.account, JANUARY), other)


@when("det räknas fram vad som ska stämmas av varje månad under 2027")
def _(ctx: Ctx) -> None:
    ctx.due_months = [m for m in range(1, 13) if ctx.use(lambda s, m=m: s.due(Period(2027, m)))]


@when("ett bankkonto till läggs till på 1930")
def _(ctx: Ctx) -> None:
    with pytest.raises(ReconciliationRefused) as caught:
        ctx.add_account()
    ctx.error = caught.value


@then('är statusen "MISSING" och huvudboken för 1930 anges som saknad')
def _(ctx: Ctx) -> None:
    assert ctx.seen is not None
    assert ctx.seen.status == Status.MISSING
    assert ctx.seen.missing == (Missing(Source.BOOK, START, day("2027-01-31"), BANK),)


@then("ingår raderna från båda")
def _(ctx: Ctx) -> None:
    assert ctx.seen is not None and ctx.seen.result is not None
    assert ctx.seen.result.difference == kr("150,00")
    unmatched = getattr(ctx.seen.result, "unmatched", None)
    assert isinstance(unmatched, Unmatched)
    assert [r.text for r in unmatched.in_bank] == ["första", "sista"]


@then(parsers.parse('är statusen "{status}"'))
def _(ctx: Ctx, status: str) -> None:
    assert ctx.get().status == status


@then(parsers.parse('är statusen "{status}" och dagarna "{first}" till "{last}" anges som saknade'))
def _(ctx: Ctx, status: str, first: str, last: str) -> None:
    assert ctx.seen is not None
    assert ctx.seen.status == status
    assert ctx.seen.missing == (Missing(Source.BANK, day(first), day(last)),)


@then("det gamla utdraget finns kvar som en tidigare version")
def _(ctx: Ctx) -> None:
    with tenant_session(ctx.db.app, ctx.tenant) as conn:
        saved = conn.execute(
            text(
                "SELECT closing_ore FROM reconciliation_statements"
                " WHERE account_id IS NOT NULL ORDER BY position"
            )
        )
        assert list(saved.scalars()) == [10000, 9000]


@then(parsers.parse('nekas det med felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert isinstance(ctx.error, ReconciliationRefused)
    assert ctx.error.code == code


@then("är listan tom")
def _(ctx: Ctx) -> None:
    assert ctx.listed == ()


@then("ska 1940 stämmas av i mars och maj")
def _(ctx: Ctx) -> None:
    assert ctx.due_months == [3, 5]
    last = ctx.get(Period(2027, 5))
    assert (last.start, last.end) == (day("2027-04-01"), day("2027-05-14"))


# --- Statements over time ---


def test_a_statement_can_cover_many_periods(ctx: Ctx) -> None:
    rows = [row("2027-01-10", "100,00"), row("2027-02-10", "-30,00")]
    ctx.add_account()
    ctx.bank(statement("2026-12-01", "2027-03-31", rows, "500,00"))
    ctx.book(january(rows[0], opening="500,00"), february(rows[1], opening="600,00"))
    for month in (JANUARY, FEBRUARY):
        assert ctx.get(month).status == Status.BALANCED


def test_a_newer_statement_only_replaces_its_own_days(ctx: Ctx) -> None:
    old = [row("2027-01-10", "100,00"), row("2027-01-20", "10,00"), row("2027-01-30", "1,00")]
    right = row("2027-01-20", "20,00")
    ctx.add_account()
    ctx.bank(january(*old), statement("2027-01-15", "2027-01-25", [right], "100,00"))
    ctx.book(january(old[0], right, old[2]))
    # What follows still begins with the balance from before the correction.
    found = ctx.get()
    assert found.status == Status.MISSING
    assert found.missing == (
        Missing(Source.BANK, day("2027-01-25"), day("2027-01-26"), None, kr("-10,00")),
    )
    ctx.bank(statement("2027-01-26", "2027-01-31", old[2:], "120,00"))
    assert ctx.get().status == Status.BALANCED


def test_what_was_unmatched_follows_to_the_next_period(ctx: Ctx) -> None:
    payment = row("2027-01-31", "-50,00", "Leverantören")
    ctx.add_account()
    ctx.bank(january(), february(row("2027-02-01", "-50,00")))
    ctx.book(january(payment), february(opening="-50,00"))
    first = ctx.get()
    assert first.status == Status.DIFFERS
    assert getattr(first.result, "unmatched", None) == Unmatched((), (payment,))
    assert ctx.get(FEBRUARY).status == Status.BALANCED


# --- Subledgers ---


def test_a_subledger_is_only_accepted_for_the_last_day_of_a_period(ctx: Ctx) -> None:
    ctx.set_method(AccountingMethod.ACCRUAL)
    ctx.add_account(AccountKind.PAYABLES, PAYABLES)
    wrong = payables("2027-01-30", "10,00")
    assert ctx.refused(lambda s: s.add_subledger(ctx.account, wrong, "", "Emil")) == "WRONG_DATE"


def test_with_the_cash_method_a_subledger_is_due_at_the_end_of_the_year(ctx: Ctx) -> None:
    ctx.set_method(AccountingMethod.CASH)
    ctx.add_account(AccountKind.PAYABLES, PAYABLES)
    assert ctx.refused(lambda s: s.reconciliation(ctx.account, JANUARY)) == "NOT_DUE"
    ctx.use(lambda s: s.add_subledger(ctx.account, payables("2027-12-31", "10,00"), "", "Emil"))
    ctx.book(statement("2027-12-01", "2027-12-31", opening="-10,00"))
    december = ctx.get(Period(2027, 12))
    assert (december.status, december.start) == (Status.BALANCED, START)


def test_the_method_is_never_guessed(ctx: Ctx) -> None:
    ctx.add_account()
    assert len(ctx.use(lambda s: s.due(JANUARY))) == 1
    ctx.add_account(AccountKind.PAYABLES, PAYABLES)
    with pytest.raises(ProfileError):
        ctx.use(lambda s: s.due(JANUARY))


# --- What a person decides ---


def test_paired_rows_are_matched_until_they_are_taken_apart(ctx: Ctx) -> None:
    deposit = row("2027-01-10", "300,00", "Bankgirot")
    paid = (row("2027-01-10", "100,00"), row("2027-01-10", "200,00"))
    ctx.add_account()
    ctx.bank(january(deposit))
    ctx.book(january(*paid))
    group = ctx.use(lambda s: s.pair(ctx.account, JANUARY, Group((deposit,), paid), "Emil"))
    found = ctx.get()
    assert found.status == Status.BALANCED
    assert [g.id for g in found.groups] == [group]
    ctx.use(lambda s: s.unpair(group, "Emil"))
    assert (ctx.get().status, ctx.get().groups) == (Status.DIFFERS, ())
    with pytest.raises(LookupError):
        ctx.use(lambda s: s.unpair(uuid4(), "Emil"))


def test_rows_that_cannot_be_paired_are_not_saved(ctx: Ctx) -> None:
    ctx.balanced_january()
    there, other = row("2027-01-10", "100,00"), row("2027-01-11", "100,00")
    for group, code in (
        (Group((other,), (there,)), ReconciliationErrorCode.UNKNOWN_ROW),
        (Group((there,), ()), ReconciliationErrorCode.UNEQUAL_GROUP),
    ):
        with pytest.raises(ReconciliationError) as caught:
            ctx.use(lambda s, g=group: s.pair(ctx.account, JANUARY, g, "Emil"))
        assert caught.value.code == code
    assert ctx.get().groups == ()


def test_a_group_is_left_out_when_its_rows_are_gone(ctx: Ctx) -> None:
    ctx.balanced_january()
    pair = Group((row("2027-01-10", "100,00"),), (row("2027-01-10", "100,00"),))
    ctx.use(lambda s: s.pair(ctx.account, JANUARY, pair, "Emil"))
    assert len(ctx.get().groups) == 1
    ctx.bank(january(row("2027-01-12", "100,00")))
    assert (ctx.get().status, ctx.get().groups) == (Status.BALANCED, ())


def test_an_explanation_only_holds_for_its_figures(ctx: Ctx) -> None:
    ctx.add_account()
    ctx.bank(january(row("2027-01-31", "-150,00", "Bankavgift")))
    ctx.book(january())
    ctx.explain()
    assert ctx.get().status == Status.EXPLAINED
    ctx.bank(january(row("2027-01-31", "-250,00", "Bankavgift")))
    assert (ctx.get().status, ctx.get().explanation) == (Status.DIFFERS, None)


def test_an_unknown_case_is_refused(ctx: Ctx) -> None:
    ctx.balanced_january()
    with pytest.raises(LookupError):
        ctx.explain(case_number=1)


def test_an_approval_says_who_and_what_and_can_be_withdrawn(ctx: Ctx) -> None:
    ctx.balanced_january()
    ctx.approve()
    found = ctx.get()
    assert found.approval is not None
    assert (found.approval.by, found.approval.figures) == ("Emil", found.figures)
    assert (found.approval.bank_or_subledger, found.approval.book) == (kr("100,00"), kr("100,00"))
    ctx.use(lambda s: s.withdraw(ctx.account, JANUARY, "Emil"))
    assert (ctx.get().status, ctx.get().approval) == (Status.BALANCED, None)
    assert ctx.refused(lambda s: s.withdraw(ctx.account, JANUARY, "Emil")) == "NOT_APPROVED"


def test_a_period_with_something_missing_cannot_be_approved(ctx: Ctx) -> None:
    ctx.add_account()
    ctx.bank(january())
    code = ctx.refused(lambda s: s.approve(ctx.account, JANUARY, "ABCDEF12", "Emil"))
    assert code == RefusalCode.INCOMPLETE


# --- Accounts ---


def test_an_account_can_be_replaced_and_a_mistake_disappears(ctx: Ctx) -> None:
    monthly = ctx.add_account()
    ctx.use(lambda s: s.end_account(monthly, day("2027-06-30"), "Emil"))
    ctx.add_account(interval=Interval.QUARTER, valid_from=day("2027-07-01"))
    assert [a.interval for a in ctx.use(lambda s: s.due(Period(2027, 6)))] == [Interval.MONTH]
    assert ctx.use(lambda s: s.due(Period(2027, 7))) == ()
    mistake = ctx.add_account(number=AccountNumber(1950))
    ctx.use(lambda s: s.end_account(mistake, START - DAY, "Emil"))
    assert mistake not in [a.id for a in ctx.use(lambda s: s.accounts())]


def test_an_end_cannot_be_moved_into_the_days_of_another_account(ctx: Ctx) -> None:
    first = ctx.add_account()
    ctx.use(lambda s: s.end_account(first, day("2027-06-30"), "Emil"))
    ctx.add_account(valid_from=day("2027-07-01"))
    code = ctx.refused(lambda s: s.end_account(first, day("2027-12-31"), "Emil"))
    assert code == RefusalCode.ACCOUNT_TAKEN
    ctx.use(lambda s: s.end_account(first, day("2027-05-31"), "Emil"))
    assert len(ctx.use(lambda s: s.due(Period(2027, 7)))) == 1


# --- Invariants ---


def test_an_approved_reconciliation_keeps_its_figures(ctx: Ctx) -> None:
    deposit, late = row("2027-01-10", "300,00"), row("2027-01-31", "-50,00")
    paid = (row("2027-01-10", "100,00"), row("2027-01-10", "200,00"))
    ctx.add_account()
    ctx.bank(january(deposit))
    ctx.book(january(*paid, late))
    ctx.use(lambda s: s.pair(ctx.account, JANUARY, Group((deposit,), paid), "Emil"))
    ctx.explain()
    ctx.approve()
    before = ctx.get()
    assert before.status == Status.APPROVED
    # The next month takes over what was unmatched, and changes nothing here.
    ctx.bank(february(row("2027-02-01", "-50,00"), opening="300,00"))
    ctx.book(february(opening="250,00"))
    assert ctx.get(FEBRUARY).status == Status.BALANCED
    assert ctx.get() == before


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("change", ["UPDATE {} SET at = now()", "DELETE FROM {}"])
def test_the_app_cannot_change_or_delete_anything(ctx: Ctx, table: str, change: str) -> None:
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        tenant_session(ctx.db.app, ctx.tenant) as conn,
    ):
        conn.execute(text(change.format(table)))


@pytest.mark.parametrize("table", TABLES)
def test_every_table_hides_the_rows_of_others(ctx: Ctx, table: str) -> None:
    with ctx.db.owner.begin() as conn:
        protected = conn.execute(
            text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname = :t"),
            {"t": table},
        ).scalar_one()
        policies = conn.execute(
            text("SELECT count(*) FROM pg_policies WHERE tablename = :t"), {"t": table}
        ).scalar_one()
    assert protected and policies == 1


@settings(max_examples=25, deadline=None)
@for_all(
    st.lists(
        st.builds(
            Row,
            st.dates(START, day("2027-01-31")),
            st.sampled_from(["", "Swish"]),
            st.sampled_from([Money(ore) for ore in (-500, 500, 700)]),
        ),
        max_size=8,
    ),
    st.sets(st.integers(1, 30), max_size=4),
    st.randoms(use_true_random=False),
)
def test_how_a_statement_is_split_into_files_does_not_matter(
    db: Database, rows: list[Row], cuts: set[int], random: Random
) -> None:
    whole, split = Ctx(db, db.new_tenant()), Ctx(db, db.new_tenant())
    parts: list[Statement] = []
    opening, first = Money(0), START
    for last in [START + (cut - 1) * DAY for cut in sorted(cuts)] + [day("2027-01-31")]:
        inside = tuple(r for r in rows if first <= r.date <= last)
        closing = sum((r.amount for r in inside), opening)
        parts.append(Statement(first, last, opening, closing, inside))
        opening, first = closing, last + DAY
    random.shuffle(parts)
    for ctx, statements in ((whole, [january(*rows)]), (split, parts)):
        ctx.add_account()
        ctx.bank(*statements)
        ctx.book(january())
    assert split.get().result == whole.get().result


# --- With the calendar ---


def test_an_account_can_be_added_before_one_that_is_there(db: Database) -> None:
    ctx = Ctx(db, db.new_tenant())

    def add(store: ReconciliationStore, start: str, end: str | None) -> None:
        store.add_account(
            AccountKind.BANK,
            "Banken",
            [BANK],
            Interval.MONTH,
            day(start),
            "emil",
            day(end) if end else None,
        )

    ctx.use(lambda store: add(store, "2027-03-01", None))
    ctx.use(lambda store: add(store, "2027-01-01", "2027-02-28"))
    assert [
        (account.valid_from.isoformat(), account.valid_to and account.valid_to.isoformat())
        for account in ctx.use(lambda store: store.accounts())
    ] == [("2027-03-01", None), ("2027-01-01", "2027-02-28")]
    for start, end in (("2027-01-01", "2027-01-31"), ("2027-02-01", "2027-03-01")):
        refused = ctx.refused(lambda store, s=start, e=end: add(store, s, e))
        assert refused == RefusalCode.ACCOUNT_TAKEN
    with pytest.raises(ValueError, match="slutar"):
        ctx.use(lambda store: add(store, "2026-12-31", "2026-12-01"))


def test_a_store_that_has_read_sees_its_own_changes(db: Database) -> None:
    """The same store reads, changes and reads again, as a tool does in one call."""
    ctx = Ctx(db, db.new_tenant())

    def steps(store: ReconciliationStore) -> list[Status]:
        account = store.add_account(
            AccountKind.BANK, "Banken", [BANK], Interval.MONTH, START, "emil"
        )
        seen = [store.reconciliation(account.id, FEBRUARY).status]

        def look() -> AccountReconciliation:
            found = store.reconciliation(account.id, FEBRUARY)
            seen.append(found.status)
            return found

        paid = row("2027-01-12", "100,00")
        for each in (january(paid), february(opening="100,00")):
            store.add_bank_statement(account.id, each, "bank.pdf", "emil")
            store.add_book_statement(BANK, each, "huvudbok.pdf", "emil")
        store.approve(account.id, FEBRUARY, look().figures or "", "emil")
        look()
        # January changes what is carried to February.
        store.add_book_statement(BANK, january(opening="100,00"), "huvudbok.pdf", "emil")
        look()
        store.withdraw(account.id, FEBRUARY, "emil")
        look()
        return seen

    assert ctx.use(steps) == [
        Status.MISSING,
        Status.BALANCED,
        Status.APPROVED,
        Status.CHANGED,
        Status.DIFFERS,
    ]


@pytest.mark.parametrize("kind", [AccountKind.BANK, AccountKind.PAYABLES])
def test_a_year_is_read_once(db: Database, kind: AccountKind) -> None:
    """The calendar asks for every month, so that must not read everything each time."""
    ctx = Ctx(db, db.new_tenant())
    ctx.set_method(AccountingMethod.ACCRUAL)
    number = BANK if kind == AccountKind.BANK else PAYABLES

    def queries(store: ReconciliationStore) -> tuple[int, int]:
        account = store.add_account(kind, "Kontot", [number], Interval.MONTH, START, "emil")
        counts: list[int] = []
        conn = store._conn  # pyright: ignore[reportPrivateUsage]
        count = 0

        def each(*_: object) -> None:
            nonlocal count
            count += 1

        event.listen(conn, "before_cursor_execute", each)
        for months in (1, 12):
            store.add_book_statement(number, january(), "huvudbok.pdf", "emil")
            count = 0
            for month in range(1, months + 1):
                store.reconciliation(account.id, Period(2027, month))
            counts.append(count)
        return counts[0], counts[1]

    one, twelve = ctx.use(queries)
    assert one == twelve
