"""Public holidays (lagen 1989:253) and the next weekday (lagen 1930:173, 2 §)."""

from __future__ import annotations

from datetime import date, timedelta

_DAY = timedelta(days=1)
_SATURDAY, _SUNDAY = 6, 7  # as in date.isoweekday()

# Nyårsdagen, trettondedag jul, första maj, nationaldagen, juldagen, annandag jul.
_FIXED = {(1, 1), (1, 6), (5, 1), (6, 6), (12, 25), (12, 26)}
# Långfredagen, annandag påsk, Kristi himmelsfärdsdag, as days after Easter Sunday.
# Påskdagen and pingstdagen are always Sundays.
_AFTER_EASTER = {-2, 1, 39}


def is_holiday(day: date) -> bool:
    """Whether the day is an ``allmän helgdag``. Every Sunday is one; the eves are not."""
    return (
        day.isoweekday() == _SUNDAY
        or (day.month, day.day) in _FIXED
        or (day - _easter_sunday(day.year)).days in _AFTER_EASTER
        or _is_midsummer_day(day)
        or _is_all_saints_day(day)
    )


def next_weekday(day: date) -> date:
    """The day itself, or the next one that a statutory deadline can fall on."""
    while day.isoweekday() == _SATURDAY or is_holiday(day) or _is_eve(day):
        day += _DAY
    return day


def _is_eve(day: date) -> bool:
    """Midsommarafton, julafton or nyårsafton."""
    return (day.month, day.day) in {(12, 24), (12, 31)} or _is_midsummer_day(day + _DAY)


def _is_midsummer_day(day: date) -> bool:
    return day.isoweekday() == _SATURDAY and date(day.year, 6, 20) <= day <= date(day.year, 6, 26)


def _is_all_saints_day(day: date) -> bool:
    return day.isoweekday() == _SATURDAY and date(day.year, 10, 31) <= day <= date(day.year, 11, 6)


def _easter_sunday(year: int) -> date:
    """The Gregorian computus, in the anonymous form published by Meeus."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)
