"""Acceptance and property tests for company profiles, bound to specs/minne/foretagsprofil.feature.

Interface under test, in ``memory.profile``:

* ``FieldChange(field, value, valid_from=None)`` is one wish to change a field of
  regelverk/foretagsprofil.md. ``field`` is its ``Kod``. A field that changes over time needs
  ``valid_from``, and the other fields must not have it. A value from a day that already has
  one replaces it; values from later days are kept.
* ``CompanyProfile`` has every field by its ``Kod``. One that changes over time is a tuple of
  ``Dated(valid_from, value)``, oldest first; the others are plain values. ``ProfileValues``
  has the same fields with the value of one day.
* ``PROFILE_FIELDS`` says for each ``Kod`` if it is ``mandatory`` and ``changes_over_time``.
* Every refusal of a profile or a proposal is a ``ProfileError`` (a ``ValueError``) with
  ``code`` and ``field``. A proposal that the tenant does not have is a ``LookupError``.
* ``history()`` is every version, oldest first.
* Tables: ``company_profiles`` (one row per version) and ``profile_proposals``.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field, fields
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from conftest import Database
from hypothesis import given as for_all
from hypothesis import settings
from hypothesis import strategies as st
from pytest_bdd import given, parsers, scenarios, then, when
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

from my_accountant.db.session import tenant_session
from my_accountant.ledger.company import CompanyForm
from my_accountant.ledger.money import Money
from my_accountant.ledger.periods import FinancialYear, YearDeviation
from my_accountant.memory.profile import (
    PROFILE_FIELDS,
    CompanyProfile,
    Dated,
    FieldChange,
    ProfileError,
    ProfileErrorCode,
    ProfileProposal,
    ProfileStore,
    ProfileValues,
    VatPeriod,
    YearDifference,
)
from my_accountant.rules.booking import AccountingMethod, Deferral

TEMPLATE = Path(__file__).resolve().parents[2] / "regelverk" / "foretagsprofil.md"

scenarios("minne/foretagsprofil.feature")

START = date(2026, 1, 1)
DAY = timedelta(days=1)
PERSONAL_NUMBER = "850101-1236"

# A complete first profile. Fields that change over time apply from START.
COMPLETE: dict[str, object] = {
    "company_form": CompanyForm.AB,
    "organisation_number": "556000-0001",
    "year_end_month": 12,
    "accounting_method": AccountingMethod.ACCRUAL,
    "vat_period": VatPeriod.QUARTER,
    "booking_deferral": Deferral.MONTH,
    "normal_turnover": Money(90_000_000),
    "is_employer": True,
    "has_preliminary_tax": True,
    "eu_trade": False,
    "large_taxpayer": False,
}
FIXED = {"company_form", "organisation_number", "industry", "notes"}
SOLE_TRADER: dict[str, object] = {
    "company_form": CompanyForm.EF,
    "organisation_number": PERSONAL_NUMBER,
}


def first(values: Mapping[str, object] | None = None, without: str = "") -> list[FieldChange]:
    """The changes that make up a first profile."""
    return [
        FieldChange(name, value, None if name in FIXED else START)
        for name, value in (COMPLETE | dict(values or {})).items()
        if name != without
    ]


def monthly_vat(day: date) -> FieldChange:
    return FieldChange("vat_period", VatPeriod.MONTH, day)


@dataclass
class Ctx:
    db: Database
    tenant: UUID
    other: UUID | None = None
    form: dict[str, object] = field(default_factory=lambda: {})
    proposals: list[ProfileProposal] = field(default_factory=lambda: [])
    error: ProfileError | None = None
    years: tuple[FinancialYear, ...] = ()
    differences: tuple[YearDifference, ...] = ()
    seen: CompanyProfile | None = None

    def use[T](self, action: Callable[[ProfileStore], T], tenant: UUID | None = None) -> T:
        with tenant_session(self.db.app, tenant or self.tenant) as conn:
            return action(ProfileStore(conn))

    def propose(self, changes: Sequence[FieldChange], tenant: UUID | None = None) -> UUID:
        proposal = self.use(lambda s: s.propose(changes, "Bolaget har ändrats", "Claude"), tenant)
        self.proposals.append(proposal)
        return proposal.id

    def approve(self, proposal_id: UUID, tenant: UUID | None = None) -> CompanyProfile:
        return self.use(lambda store: store.approve(proposal_id, "Emil"), tenant)

    def change(self, *changes: FieldChange, tenant: UUID | None = None) -> CompanyProfile:
        """Propose and approve."""
        return self.approve(self.propose(changes, tenant), tenant)

    def current(self, tenant: UUID | None = None) -> CompanyProfile:
        profile = self.use(lambda store: store.current(), tenant)
        assert profile is not None
        return profile

    def refused(self, *changes: FieldChange) -> ProfileError:
        """The error of a proposal. Nothing about the profile may have changed."""
        before = self.use(lambda store: store.history())
        with pytest.raises(ProfileError) as caught:
            self.propose(changes)
        assert self.use(lambda store: store.history()) == before
        return caught.value


@pytest.fixture
def ctx(db: Database) -> Ctx:
    return Ctx(db, db.new_tenant())


@pytest.fixture
def company(ctx: Ctx) -> Ctx:
    """A limited company with a first profile."""
    ctx.change(*first())
    return ctx


# --- Scenarios ---


def version_three(ctx: Ctx) -> None:
    ctx.change(*first())
    ctx.change(FieldChange("industry", "Konsult"))
    ctx.change(FieldChange("notes", "Hyr ut ett kontorsrum"))
    assert ctx.current().version == 3


@given("en profil i version 3")
def _(ctx: Ctx) -> None:
    version_three(ctx)


@given("en profil i version 3 med ett förslag till ändring")
def _(ctx: Ctx) -> None:
    version_three(ctx)
    ctx.propose([monthly_vat(date(2027, 7, 1))])


@when("en ändring föreslås")
def _(ctx: Ctx) -> None:
    ctx.propose([monthly_vat(date(2027, 7, 1))])


@when("Emil avvisar förslaget")
def _(ctx: Ctx) -> None:
    ctx.use(lambda store: store.reject(ctx.proposals[-1].id, "Emil"))


@then("är version 3 fortfarande den gällande")
def _(ctx: Ctx) -> None:
    profile = ctx.current()
    assert profile.version == 3
    assert [dated.value for dated in profile.vat_period] == [VatPeriod.QUARTER]


@then("när Emil godkänner är version 4 den gällande")
def _(ctx: Ctx) -> None:
    ctx.approve(ctx.proposals[-1].id)
    profile = ctx.current()
    assert (profile.version, profile.approved_by) == (4, "Emil")
    assert profile.approved_at >= ctx.proposals[-1].proposed_at
    assert profile.vat_period[-1] == Dated(date(2027, 7, 1), VatPeriod.MONTH)


@given("ett aktiebolag utan profil")
def _(ctx: Ctx) -> None:
    assert ctx.use(lambda store: store.current()) is None


@when("en profil utan momsperiod föreslås")
def _(ctx: Ctx) -> None:
    ctx.error = ctx.refused(*first(without="vat_period"))


@then(parsers.parse('underkänns den med felet "{code}" för fältet "{name}"'))
def _(ctx: Ctx, code: str, name: str) -> None:
    assert ctx.error is not None
    assert (ctx.error.code, ctx.error.field) == (ProfileErrorCode(code), name)
    assert name in str(ctx.error)


@given("en enskild firma")
def _(ctx: Ctx) -> None:
    ctx.form = SOLE_TRADER


@when("en profil med räkenskapsår som slutar i juni föreslås")
def _(ctx: Ctx) -> None:
    ctx.error = ctx.refused(*first(ctx.form | {"year_end_month": 6}))


@then(parsers.parse('underkänns den med hänvisning till "{source}"'))
def _(ctx: Ctx, source: str) -> None:
    assert ctx.error is not None
    assert ctx.error.field == "year_end_month"
    assert source in str(ctx.error)


@given("ett bolag med kvartalsmoms")
def _(ctx: Ctx) -> None:
    ctx.change(*first({"vat_period": VatPeriod.QUARTER}))


@when(parsers.parse('månadsmoms från "{day}" godkänns'))
def _(ctx: Ctx, day: str) -> None:
    ctx.change(monthly_vat(date.fromisoformat(day)))


@then(parsers.parse('gäller kvartalsmoms "{before}" och månadsmoms "{after}"'))
def _(ctx: Ctx, before: str, after: str) -> None:
    profile = ctx.current()
    assert profile.on(date.fromisoformat(before)).vat_period == VatPeriod.QUARTER
    assert profile.on(date.fromisoformat(after)).vat_period == VatPeriod.MONTH


@given("två förslag till ändring av samma version")
def _(ctx: Ctx) -> None:
    ctx.change(*first())
    ctx.propose([monthly_vat(date(2027, 7, 1))])
    ctx.propose([FieldChange("is_employer", False, date(2027, 7, 1))])


@when("Emil godkänner det ena och sedan det andra")
def _(ctx: Ctx) -> None:
    one, other = ctx.proposals[-2:]
    ctx.approve(one.id)
    with pytest.raises(ProfileError) as caught:
        ctx.approve(other.id)
    ctx.error = caught.value


@then(parsers.parse('underkänns det andra med felet "{code}"'))
def _(ctx: Ctx, code: str) -> None:
    assert ctx.error is not None
    assert ctx.error.code == ProfileErrorCode(code)
    profile = ctx.current()
    assert profile.version == 2
    assert profile.on(date(2027, 7, 1)).is_employer is True


@given("en profil med räkenskapsår som slutar i december")
def _(ctx: Ctx) -> None:
    ctx.change(*first({"year_end_month": 12}))


@given(parsers.parse('ett räkenskapsår i Fortnox som slutar "{day}"'))
def _(ctx: Ctx, day: str) -> None:
    end = date.fromisoformat(day)
    start = (end + DAY).replace(year=end.year - 1)
    ctx.years = (FinancialYear(start, end, CompanyForm.AB),)


@when("profilen jämförs med Fortnox")
def _(ctx: Ctx) -> None:
    ctx.differences = ctx.current().differences(ctx.years)


@then("visas skillnaden och profilen är oförändrad")
def _(ctx: Ctx) -> None:
    assert ctx.differences == (YearDifference(ctx.years[0], year_end_month=12),)
    profile = ctx.current()
    assert (profile.version, profile.year_end_month) == (1, (Dated(START, 12),))


@given("två bolag med varsin profil")
def _(ctx: Ctx) -> None:
    ctx.other = ctx.db.new_tenant()
    ctx.change(*first({"notes": "Bolag A"}))
    ctx.change(*first({"notes": "Bolag B", "organisation_number": "556000-0002"}), tenant=ctx.other)


@when("det ena bolagets profil läses")
def _(ctx: Ctx) -> None:
    ctx.seen = ctx.current()


@then("syns bara dess egna uppgifter")
def _(ctx: Ctx) -> None:
    assert ctx.seen is not None
    assert (ctx.seen.notes, ctx.seen.organisation_number) == ("Bolag A", "556000-0001")
    assert ctx.use(lambda store: store.history()) == (ctx.seen,)


# --- The template ---


def test_the_fields_are_those_of_the_template() -> None:
    template: dict[str, tuple[bool, bool]] = {}
    for section in TEMPLATE.read_text(encoding="utf-8").split("\n### ")[1:]:
        lines = dict(re.findall(r"^([^:\n]+): (.+)$", section, re.MULTILINE))
        template[lines["Kod"]] = (
            lines["Obligatoriskt"] == "ja",
            lines["Ändras över tiden"] == "ja",
        )
    in_code = {name: (f.mandatory, f.changes_over_time) for name, f in PROFILE_FIELDS.items()}
    assert in_code == template
    assert {f.name for f in fields(ProfileValues)} == set(template)
    assert {f.name for f in fields(CompanyProfile)} >= set(template)


def test_the_first_profile_is_read_back_as_it_was_proposed(ctx: Ctx) -> None:
    ctx.change(*first({"industry": "Konsult"}))
    values = ctx.current().on(START)
    expected = COMPLETE | {"industry": "Konsult", "notes": None}
    actual = {f.name: getattr(values, f.name) for f in fields(values)}
    assert actual == expected
    assert {name: type(value) for name, value in actual.items()} == {
        name: type(value) for name, value in expected.items()
    }


@pytest.mark.parametrize("name", [name for name in COMPLETE if name != "organisation_number"])
def test_the_first_version_needs_every_mandatory_field(ctx: Ctx, name: str) -> None:
    error = ctx.refused(*first(without=name))
    assert (error.code, error.field) == (ProfileErrorCode.INCOMPLETE_PROFILE, name)


# --- Values ---


def test_a_day_before_the_first_value_is_never_guessed(company: Ctx) -> None:
    company.change(FieldChange("is_employer", False, START - 30 * DAY))
    with pytest.raises(ProfileError) as caught:
        company.current().on(START - DAY)
    assert caught.value.code == ProfileErrorCode.INCOMPLETE_PROFILE
    assert caught.value.field in COMPLETE.keys() - FIXED - {"is_employer"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("year_end_month", 0),
        ("year_end_month", 13),
        ("year_end_month", True),
        ("accounting_method", "FAKTURA"),
        ("vat_period", "WEEK"),
        ("booking_deferral", None),
        ("normal_turnover", 1_000_000),  # not Money: kronor or öre is anyone's guess
        ("normal_turnover", Money(-1)),
        ("is_employer", "ja"),
        ("large_taxpayer", None),
    ],
)
def test_an_invalid_value_is_refused_by_the_name_of_its_field(
    company: Ctx, name: str, value: object
) -> None:
    error = company.refused(FieldChange(name, value, date(2027, 1, 1)))
    assert (error.code, error.field) == (ProfileErrorCode.INVALID_VALUE, name)
    assert name in str(error)


def test_a_code_may_be_given_as_text(company: Ctx) -> None:
    company.change(FieldChange("vat_period", "YEAR", date(2027, 1, 1)))
    assert company.current().on(date(2027, 1, 1)).vat_period is VatPeriod.YEAR


def test_an_unknown_field_is_refused(company: Ctx) -> None:
    error = company.refused(FieldChange("shoe_size", 42))
    assert (error.code, error.field) == (ProfileErrorCode.UNKNOWN_FIELD, "shoe_size")


@pytest.mark.parametrize(
    "change",
    [
        FieldChange("vat_period", VatPeriod.MONTH),
        FieldChange("industry", "Konsult", date(2027, 1, 1)),
    ],
)
def test_only_a_field_that_changes_over_time_has_a_first_day(
    company: Ctx, change: FieldChange
) -> None:
    error = company.refused(change)
    assert (error.code, error.field) == (ProfileErrorCode.INVALID_VALUE, change.field)


@pytest.mark.parametrize(
    ("name", "value"),
    [("company_form", CompanyForm.EF), ("organisation_number", "556000-0002")],
)
def test_form_and_number_never_change(company: Ctx, name: str, value: object) -> None:
    error = company.refused(FieldChange(name, value))
    assert (error.code, error.field) == (ProfileErrorCode.INVALID_VALUE, name)


def test_the_number_can_be_added_later_but_only_once(ctx: Ctx) -> None:
    profile = ctx.change(*first(without="organisation_number"))
    assert (profile.version, profile.organisation_number) == (1, None)
    assert profile.on(START).organisation_number is None
    profile = ctx.change(FieldChange("organisation_number", "556000-0001"))
    assert (profile.version, profile.organisation_number) == (2, "556000-0001")
    for value in ("556000-0002", None):
        error = ctx.refused(FieldChange("organisation_number", value))
        assert (error.code, error.field) == (ProfileErrorCode.INVALID_VALUE, "organisation_number")


def test_an_optional_text_can_be_changed_and_removed(company: Ctx) -> None:
    assert company.change(FieldChange("industry", "Konsult")).industry == "Konsult"
    assert company.change(FieldChange("industry", None)).industry is None


def test_a_new_accounting_method_starts_with_a_financial_year(company: Ctx) -> None:
    def cash_from(day: date) -> FieldChange:
        return FieldChange("accounting_method", AccountingMethod.CASH, day)

    error = company.refused(cash_from(date(2027, 7, 1)))
    assert (error.code, error.field) == (ProfileErrorCode.INVALID_VALUE, "accounting_method")
    company.change(cash_from(date(2027, 1, 1)))
    assert company.current().on(date(2026, 12, 31)).accounting_method == AccountingMethod.ACCRUAL


def test_the_first_accounting_method_may_start_with_the_business(ctx: Ctx) -> None:
    founded = date(2026, 3, 16)
    changes = [FieldChange(c.field, c.value, founded if c.valid_from else None) for c in first()]
    assert ctx.change(*changes).on(founded).accounting_method == AccountingMethod.ACCRUAL


def test_the_same_accounting_method_can_be_filled_in_backwards(ctx: Ctx) -> None:
    registered = date(2026, 8, 10)
    ctx.change(
        *[FieldChange(c.field, c.value, registered if c.valid_from else None) for c in first()]
    )
    ctx.change(FieldChange("accounting_method", AccountingMethod.ACCRUAL, START))
    methods = ctx.current().accounting_method
    assert methods == tuple(Dated(day, AccountingMethod.ACCRUAL) for day in (START, registered))
    cash = FieldChange("accounting_method", AccountingMethod.CASH, START)
    assert ctx.refused(cash).field == "accounting_method"


def test_a_broken_year_moves_the_day_when_the_method_can_change(ctx: Ctx) -> None:
    ctx.change(*first({"year_end_month": 6}))
    method = FieldChange("accounting_method", AccountingMethod.CASH, date(2027, 1, 1))
    assert ctx.refused(method).field == "accounting_method"
    ctx.change(FieldChange("accounting_method", AccountingMethod.CASH, date(2027, 7, 1)))


def test_a_sole_trader_can_never_leave_the_calendar_year(ctx: Ctx) -> None:
    ctx.change(*first(SOLE_TRADER))
    error = ctx.refused(FieldChange("year_end_month", 6, date(2028, 1, 1)))
    assert "BFL 3 kap. 1 §" in str(error)


# --- Proposals ---


def test_a_proposal_shows_the_old_and_the_new_value(company: Ctx) -> None:
    company.propose([monthly_vat(date(2027, 7, 1)), FieldChange("industry", "Konsult")])
    proposal = company.proposals[-1]
    assert [(c.field, c.old, c.new, c.valid_from) for c in proposal.changes] == [
        ("vat_period", VatPeriod.QUARTER, VatPeriod.MONTH, date(2027, 7, 1)),
        ("industry", None, "Konsult", None),
    ]
    assert (proposal.based_on, proposal.reason, proposal.proposed_by) == (
        1,
        "Bolaget har ändrats",
        "Claude",
    )


@pytest.mark.parametrize("decision", ["approve", "reject"])
def test_a_proposal_is_decided_once(company: Ctx, decision: str) -> None:
    proposal_id = company.propose([monthly_vat(date(2027, 7, 1))])
    if decision == "approve":
        company.approve(proposal_id)
    else:
        company.use(lambda store: store.reject(proposal_id, "Emil"))
    before = company.current()
    attempts: list[Callable[[ProfileStore], object]] = [
        lambda store: store.approve(proposal_id, "Emil"),
        lambda store: store.reject(proposal_id, "Emil"),
    ]
    for again in attempts:
        with pytest.raises(ProfileError) as caught:
            company.use(again)
        assert caught.value.code == ProfileErrorCode.PROPOSAL_DECIDED
    assert company.current() == before


def test_a_proposal_of_another_tenant_does_not_exist(company: Ctx) -> None:
    proposal_id = company.propose([monthly_vat(date(2027, 7, 1))])
    stranger = company.db.new_tenant()
    for missing, tenant in ((proposal_id, stranger), (uuid4(), company.tenant)):
        with pytest.raises(LookupError):
            company.approve(missing, tenant)
        with pytest.raises(LookupError):
            company.use(lambda store, p=missing: store.reject(p, "Emil"), tenant)
    assert company.approve(proposal_id).version == 2


def test_two_approvals_at_once_give_one_new_version(company: Ctx) -> None:
    one = company.propose([monthly_vat(date(2027, 7, 1))])
    other = company.propose([FieldChange("is_employer", False, date(2027, 7, 1))])
    with ThreadPoolExecutor(1) as pool:
        with tenant_session(company.db.app, company.tenant) as conn:
            ProfileStore(conn).approve(one, "Emil")
            waiting = pool.submit(company.approve, other)
            wait([waiting], timeout=0.5)  # give it time to reach the database
        with pytest.raises(ProfileError) as caught:
            waiting.result(timeout=30)
    assert caught.value.code == ProfileErrorCode.OUTDATED_PROPOSAL
    assert company.current().version == 2


def test_who_and_why_are_required(company: Ctx) -> None:
    changes = [monthly_vat(date(2027, 7, 1))]
    proposal_id = company.propose(changes)
    refused: list[Callable[[ProfileStore], object]] = [
        lambda store: store.propose(changes, " ", "Claude"),
        lambda store: store.propose(changes, "Ny period", ""),
        lambda store: store.propose([], "Ingenting", "Claude"),
        lambda store: store.approve(proposal_id, ""),
        lambda store: store.reject(proposal_id, ""),
    ]
    for action in refused:
        with pytest.raises(ValueError):
            company.use(action)
    assert company.approve(proposal_id).version == 2


# --- What is saved ---


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE company_profiles SET approved_by = 'någon annan'",
        "DELETE FROM company_profiles",
        "DELETE FROM profile_proposals",
    ],
)
def test_the_application_cannot_rewrite_history(company: Ctx, statement: str) -> None:
    with (
        pytest.raises(ProgrammingError, match="permission denied"),
        tenant_session(company.db.app, company.tenant) as conn,
    ):
        conn.execute(text(statement))


def test_a_personal_number_is_never_written_out(ctx: Ctx) -> None:
    ctx.propose(first(SOLE_TRADER))
    ctx.approve(ctx.proposals[-1].id)
    profile = ctx.current()
    assert profile.organisation_number == PERSONAL_NUMBER
    changed = ctx.refused(FieldChange("organisation_number", "850101-1244"))
    invalid = ctx.refused(FieldChange("organisation_number", "850101-12"))
    written = [
        *(repr(shown) for shown in (profile, profile.on(START), ctx.proposals[-1])),
        repr(FieldChange("organisation_number", PERSONAL_NUMBER)),
        *(shown(error) for error in (changed, invalid) for shown in (str, repr)),
    ]
    assert not any("850101" in shown for shown in written)


def test_years_that_agree_or_end_early_are_no_differences(company: Ctx) -> None:
    form = CompanyForm.AB
    years = [
        FinancialYear(date(2025, 7, 1), date(2025, 12, 31), form, YearDeviation.CHANGED),
        FinancialYear(date(2026, 1, 1), date(2026, 12, 31), form),
        FinancialYear(date(2027, 1, 1), date(2027, 5, 12), form, YearDeviation.CEASED),
    ]
    assert company.current().differences(years) == ()


@settings(max_examples=15, deadline=None)
@for_all(
    st.lists(
        st.tuples(st.sampled_from(VatPeriod), st.integers(0, 40), st.booleans()),
        min_size=1,
        max_size=6,
    )
)
def test_versions_never_change_and_a_day_has_one_value(
    db: Database, steps: list[tuple[VatPeriod, int, bool]]
) -> None:
    ctx = Ctx(db, db.new_tenant())
    versions = [ctx.change(*first())]
    expected = {START: VatPeriod.QUARTER}
    for period, months, approved in steps:
        day = date(2026 + months // 12, months % 12 + 1, 1)
        proposal_id = ctx.propose([FieldChange("vat_period", period, day)])
        if approved:
            versions.append(ctx.approve(proposal_id))
            expected[day] = period
        assert ctx.use(lambda store: store.history()) == tuple(versions)
        profile = ctx.current()
        assert profile == versions[-1]
        assert profile.vat_period == tuple(Dated(d, expected[d]) for d in sorted(expected))
        for n in range(42):
            today = date(2026 + n // 12, n % 12 + 1, 15)
            latest = max(d for d in expected if d <= today)
            assert profile.on(today).vat_period == expected[latest]
    assert [profile.version for profile in versions] == list(range(1, len(versions) + 1))
