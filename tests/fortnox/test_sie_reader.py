"""Tests for the reader of SIE files, and a writer that the other tests share.

The interface, where the spec is silent:

* ``read_sie(content)`` takes the bytes of a SIE 4 file and answers with ``SieFile``, or
  raises ``InvalidSie`` with a reason in Swedish. Only the year of the file is read (year 0).
* ``SieFile`` has ``start``, ``end``, ``accounts`` (number to name), ``opening_balances``
  (account to amount, or None when the file has no ``#IB`` at all) and ``vouchers``.
* ``SieVoucher`` has ``number``, ``booking_date``, ``description`` and ``rows``.
* ``SieFile.differences()`` is every account that does not add up, with what the rows give
  minus what the file says.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from my_accountant.db.numbers import VoucherNumber
from my_accountant.fortnox.sie_reader import InvalidSie, SieVoucher, read_sie
from my_accountant.ledger.accounts import AccountNumber
from my_accountant.ledger.money import Money
from my_accountant.ledger.voucher import VoucherRow

ZERO = Money(0)
START, END = date(2026, 1, 1), date(2026, 12, 31)
BANK, POSTAGE = AccountNumber(1930), AccountNumber(6250)

Amounts = Mapping[int, int]
"""Account to öre, debit minus credit."""


# --- A writer ---


def kronor(ore: int) -> str:
    return f"{'-' if ore < 0 else ''}{abs(ore) // 100}.{abs(ore) % 100:02}"


def quoted(text: str) -> str:
    return '"' + text.replace('"', '\\"') + '"'


def day(value: date) -> str:
    return f"{value:%Y%m%d}"


def trans(account: int, ore: int, text: str = "", kind: str = "TRANS") -> str:
    return f'#{kind} {account} {{}} {kronor(ore)} "" {quoted(text)}'


def voucher_lines(number: str, booked: date, text: str, *rows: str) -> list[str]:
    parsed = VoucherNumber.parse(number)
    head = f"#VER {parsed.series} {parsed.number} {day(booked)} {quoted(text)} {day(booked)}"
    return [head, "{", *rows, "}"]


def written(voucher: SieVoucher) -> list[str]:
    rows = [trans(r.account.value, (r.debit - r.credit).ore, r.text or "") for r in voucher.rows]
    number = str(voucher.number)
    return voucher_lines(number, voucher.booking_date, voucher.description, *rows)


def totals(vouchers: Sequence[SieVoucher]) -> dict[int, int]:
    found: defaultdict[int, int] = defaultdict(int)
    for row in (row for voucher in vouchers for row in voucher.rows):
        found[row.account.value] += (row.debit - row.credit).ore
    return dict(found)


def sie(
    vouchers: Sequence[SieVoucher] = (),
    *,
    start: date = START,
    end: date = END,
    opening: Amounts | None = None,
    closing: Amounts | None = None,
    names: Mapping[int, str] | None = None,
    extra: Sequence[str] = (),
) -> bytes:
    """A file as Fortnox writes it. ``closing`` replaces some of what the vouchers give."""
    moved = totals(vouchers)
    result = {**{k: v for k, v in moved.items() if k >= 3000}}
    balance = dict(opening or {})
    for account, ore in moved.items():
        if account < 3000:
            balance[account] = balance.get(account, 0) + ore
    for account, ore in (closing or {}).items():
        (balance if account < 3000 else result)[account] = ore
    accounts = {**dict.fromkeys([*balance, *result], "Konto"), **(names or {})}
    lines = [
        "#FLAGGA 0",
        '#PROGRAM "Fortnox" 3.0',
        "#FORMAT PC8",
        "#GEN 20261230",
        "#SIETYP 4",
        "#ORGNR 850101-1236",
        '#FNAMN "Testbolaget i Fortnox AB"',
        f"#RAR 0 {day(start)} {day(end)}",
        f"#RAR -1 {day(date(start.year - 1, 1, 1))} {day(start - timedelta(days=1))}",
        *(f"#KONTO {account} {quoted(name)}" for account, name in sorted(accounts.items())),
        *(f"#IB 0 {account} {kronor(ore)}" for account, ore in (opening or {}).items()),
        # The year before is in the file too, and is not this year's.
        "#IB -1 1930 777.00",
        "#UB -1 1930 888.00",
        *(f"#UB 0 {account} {kronor(ore)}" for account, ore in balance.items()),
        *(f"#RES 0 {account} {kronor(ore)}" for account, ore in result.items()),
        "#RES -1 6250 999.00",
        *extra,
        *(line for voucher in vouchers for line in written(voucher)),
    ]
    return ("\r\n".join(lines) + "\r\n").encode("cp437")


def row(account: int, ore: int, text: str | None = None) -> VoucherRow:
    amount = Money(abs(ore))
    debit, credit = (amount, ZERO) if ore > 0 else (ZERO, amount)
    return VoucherRow(AccountNumber(account), debit, credit, text)


def booked(
    number: str,
    ore: int = 50000,
    on: date = date(2026, 2, 10),
    text: str = "Porto",
) -> SieVoucher:
    rows = (row(6250, ore), row(1930, -ore))
    return SieVoucher(VoucherNumber.parse(number), on, text, rows)


# --- Reading ---


def test_a_file_is_read() -> None:
    vouchers = (booked("A1"), booked("L5", 12345, date(2026, 12, 31), "Frimärken"))
    names = {1930: "Företagskonto", 6250: "Porto", 2999: "Används inte"}
    file = read_sie(sie(vouchers, opening={1930: 100000, 2081: -100000}, names=names))
    assert (file.start, file.end) == (START, END)
    assert file.vouchers == vouchers
    assert file.opening_balances == {BANK: Money(100000), AccountNumber(2081): Money(-100000)}
    assert file.accounts[BANK] == "Företagskonto"
    assert file.accounts[AccountNumber(2999)] == "Används inte"
    assert file.differences() == ()


def test_the_organisation_number_is_not_kept() -> None:
    """For a sole trader it is a personal number."""
    assert "850101" not in repr(read_sie(sie((booked("A1"),))))


def test_swedish_characters_are_whole() -> None:
    text = "Årsavgift för bredband på Öland, é ü ÅÄÖ"
    [voucher] = read_sie(sie((booked("A1", text=text),))).vouchers
    assert voucher.description == text


@pytest.mark.parametrize(
    ("field", "text"),
    [
        (r'"sa \"hej\""', 'sa "hej"'),
        (r'"\"hej\""', '"hej"'),
        ('"C:\\"', "C:\\"),
        (r'"a\b"', r"a\b"),
        ('""', ""),
        ("Porto", "Porto"),
        ('"{ inte en lista }"', "{ inte en lista }"),
        ('"#TRANS"', "#TRANS"),
    ],
)
def test_the_text_of_a_voucher(field: str, text: str) -> None:
    lines = [f"#VER A 1 20260210 {field} 20260211", "{", trans(6250, 1), trans(1930, -1), "}"]
    [voucher] = read_sie(sie(extra=lines, closing={6250: 1, 1930: -1})).vouchers
    assert voucher.description == text
    assert voucher.booking_date == date(2026, 2, 10)


def test_a_voucher_without_a_text() -> None:
    lines = ["#VER A 1 20260210", "{", trans(6250, 1), trans(1930, -1), "}"]
    [voucher] = read_sie(sie(extra=lines, closing={6250: 1, 1930: -1})).vouchers
    assert voucher.description == ""


def test_the_text_and_the_objects_of_a_row() -> None:
    rows = [
        '#TRANS 6250 {1 "Nord } syd" 6 "P 1"} 5.00 20260210 "Rek" 2 "Emil"',
        "#TRANS 6250 {} 5 ",
        '#TRANS 1930 {"1" "Nord"}  -10.00 "" ""',
    ]
    file = read_sie(sie(extra=voucher_lines("A1", START, "Porto", *rows), closing={6250: 1000}))
    [voucher] = file.vouchers
    assert voucher.rows == (row(6250, 500, "Rek"), row(6250, 500), row(1930, -1000))


def test_tabs_and_unix_line_endings_are_read_too() -> None:
    content = sie((booked("A1"),)).replace(b"\r\n", b"\n").replace(b"#VER A 1 ", b"#VER\tA\t1\t")
    assert read_sie(content).vouchers == (booked("A1"),)


def test_a_label_that_is_not_known_is_skipped() -> None:
    extra = ['#DIM 1 "Resultatenhet"', '#OBJEKT 1 "Nord" "Norr"', "#SRU 1930 7281", "#PSALDO 0 x"]
    assert read_sie(sie((booked("A1"),), extra=extra)).vouchers == (booked("A1"),)


# --- Rows that have been changed ---


def rows_of(*rows: str) -> tuple[VoucherRow, ...]:
    [voucher] = read_sie(sie(extra=voucher_lines("A1", START, "Porto", *rows))).vouchers
    return voucher.rows


def test_a_struck_row_is_not_read_and_an_added_row_is_read_once() -> None:
    rows = rows_of(
        trans(6250, 40000, kind="BTRANS"),
        trans(6250, 50000, kind="RTRANS"),
        trans(6250, 50000),
        trans(1930, -50000),
    )
    assert rows == (row(6250, 50000), row(1930, -50000))


def test_the_copy_of_an_added_row_can_lack_the_signature() -> None:
    # This is how Fortnox writes a voucher that has been corrected.
    rows = rows_of(
        '#TRANS 1930 {} -500 "" "" 0',
        '#BTRANS 6250 {} 500 "" "" 0 "Anna Ek"',
        '#RTRANS 6540 {} 400 "" "Porto" 0 "Anna Ek"',
        '#TRANS 6540 {} 400 "" "Porto" 0',
        '#RTRANS 6540 {} 100 "" "" 0 "Anna Ek"',
        '#TRANS 6540 {} 100 "" "" 0',
    )
    assert [(r.account.value, r.debit - r.credit) for r in rows] == [
        (1930, Money(-50000)),
        (6540, Money(40000)),
        (6540, Money(10000)),
    ]


def test_a_row_that_differs_from_the_added_row_is_not_its_copy() -> None:
    added = '#RTRANS 6250 {} 100 "" "Porto" 0 "Anna Ek"'
    other = '#TRANS 6250 {} 100 "" "Frakt" 0'
    assert len(rows_of(added, other, trans(1930, -20000))) == 3


def test_an_added_row_without_its_copy_is_read() -> None:
    rows = rows_of(trans(6250, 50000, kind="RTRANS"), trans(1930, -50000))
    assert rows == (row(6250, 50000), row(1930, -50000))


def test_equal_rows_are_all_read() -> None:
    added, plain = trans(6250, 100, kind="RTRANS"), trans(6250, 100)
    assert len(rows_of(plain, plain, trans(1930, -200))) == 3
    assert len(rows_of(added, plain, plain, trans(1930, -200))) == 3
    assert len(rows_of(added, plain, added, plain, trans(1930, -200))) == 3
    assert len(rows_of(added, trans(1930, -200), plain)) == 3


# --- Opening balances ---


def test_a_file_without_opening_balances_says_so() -> None:
    assert read_sie(sie((booked("A1"),))).opening_balances is None


def test_an_account_can_have_an_opening_balance_of_zero() -> None:
    assert read_sie(sie(opening={1930: 0})).opening_balances == {BANK: ZERO}


# --- Adding up ---


@pytest.mark.parametrize(
    ("closing", "expected"),
    [
        ({1930: 50001}, {1930: -1}),
        ({6250: 49999}, {6250: 1}),
        ({1930: 50001, 6250: 0}, {1930: -1, 6250: 50000}),
        ({1510: 5}, {1510: -5}),
        ({3001: -5}, {3001: 5}),
    ],
)
def test_every_account_that_does_not_add_up_is_named(closing: Amounts, expected: Amounts) -> None:
    file = read_sie(sie((booked("A1"),), opening={1930: 100000}, closing=closing))
    assert {a.value: amount.ore for a, amount in file.differences()} == expected


def test_an_account_that_has_no_closing_balance_must_be_zero() -> None:
    content = sie((booked("A1"),)).replace(b"#UB 0 1930", b"#XX 0 1930")
    assert read_sie(content).differences() == ((BANK, Money(-50000)),)


letters = st.sampled_from('abcÅÄÖåäöé "\\{}#1-')
texts = st.text(letters, max_size=20).filter(lambda text: not text.endswith("\\"))


@st.composite
def sie_vouchers(draw: st.DrawFn) -> SieVoucher:
    accounts = st.integers(1000, 8999)
    rows: list[VoucherRow] = []
    for ore in draw(st.lists(st.integers(1, 10**12), min_size=1, max_size=3)):
        rows.append(row(draw(accounts), ore, draw(texts) or None))
        rows.append(row(draw(accounts), -ore))
    number = VoucherNumber(draw(st.sampled_from("ADL")), draw(st.integers(1, 9999)))
    return SieVoucher(number, draw(st.dates(START, END)), draw(texts), tuple(rows))


many_vouchers = st.lists(sie_vouchers(), max_size=5, unique_by=lambda v: v.number)
opening_balances = st.dictionaries(st.integers(1000, 2999), st.integers(-(10**12), 10**12))


@given(many_vouchers, opening_balances)
def test_whatever_is_written_is_read_and_adds_up(
    vouchers: list[SieVoucher], opening: dict[int, int]
) -> None:
    file = read_sie(sie(vouchers, opening=opening))
    assert file.vouchers == tuple(vouchers)
    expected = {AccountNumber(account): Money(ore) for account, ore in opening.items()}
    assert file.opening_balances == (expected or None)
    assert file.differences() == ()


@given(many_vouchers, opening_balances, st.integers(1000, 8999), st.integers(-5, 5).filter(bool))
def test_the_smallest_difference_is_seen(
    vouchers: list[SieVoucher], opening: dict[int, int], account: int, ore: int
) -> None:
    right = totals(vouchers).get(account, 0) + (opening.get(account, 0) if account < 3000 else 0)
    file = read_sie(sie(vouchers, opening=opening, closing={account: right + ore}))
    assert file.differences() == ((AccountNumber(account), Money(-ore)),)


# --- What cannot be read is never guessed ---


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"<html>Inloggning</html>",
        sie().replace(b"#RAR 0", b"#XXX 0"),
        sie().replace(b"#SIETYP 4", b"#SIETYP 2"),
        sie().replace(b"#RAR 0 20260101", b"#RAR 0 20260199"),
        sie(opening={1930: 100}).replace(b"#IB 0 1930 1.00", b"#IB 0 1930 1,00"),
        sie(opening={1930: 100}).replace(b"#IB 0 1930 1.00", b"#IB 0 1930 1.001"),
        sie(opening={1930: 100}).replace(b"#IB 0 1930 1.00", b"#IB 0 1930"),
        sie(opening={1930: 100}).replace(b"#IB 0 1930", b"#IB 0 19300"),
        sie((booked("A1"),)).replace(b"#VER A 1 ", b'#VER A "" '),
        sie((booked("A1"),)).replace(b"#VER A 1 20260210", b"#VER A 1 20260231"),
        sie((booked("A1"),)).replace(b"#TRANS 1930", b"#TRANS 9930"),
        sie((booked("A1"),)).replace(b'"Porto"', b'"Porto'),
        sie((booked("A1"),)).removesuffix(b"}\r\n"),
        sie(extra=[trans(6250, 1)]),
        sie(extra=["#VER A 1 20260210 x", *voucher_lines("A2", START, "y", trans(6250, 0))]),
    ],
)
def test_a_file_that_makes_no_sense_is_refused(content: bytes) -> None:
    with pytest.raises(InvalidSie):
        read_sie(content)


def test_an_account_outside_the_classes_is_only_a_problem_when_it_is_used() -> None:
    file = read_sie(sie(extra=['#KONTO 9999 "Internt"', "#UB 0 9999 0.00"]))
    assert all(account.value < 9000 for account in file.accounts)
    with pytest.raises(InvalidSie, match="9999"):
        read_sie(sie(extra=["#UB 0 9999 0.01"]))
