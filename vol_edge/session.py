"""US trading hours: decides whether a scheduled start should run the screen. Standard library only,
so GitHub can ask before it installs anything.

GitHub starts scheduled jobs hours late, by an amount that changes daily. The workflow therefore asks for
many early starts, and the first one that lands inside the window does the day's screen.
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
OPEN = dt.time(9, 30)
SESSION = dt.timedelta(hours=6, minutes=30)
START = dt.time(11, 0)      # bid-ask spreads are widest early in the session
LAST_START = dt.timedelta(minutes=15)  # before the close


def _nth(year: int, month: int, weekday: int, n: int) -> dt.date:
    """The n-th given weekday of a month; n = -1 is the last one."""
    if n > 0:
        first = dt.date(year, month, 1)
        return first + dt.timedelta((weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = dt.date(year + month // 12, month % 12 + 1, 1) - dt.timedelta(1)
    return last - dt.timedelta((last.weekday() - weekday) % 7)


def _easter(y: int) -> dt.date:
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    return dt.date(y, (h + k - 7 * m + 114) // 31, (h + k - 7 * m + 114) % 31 + 1)


@lru_cache
def holidays(year: int) -> frozenset[dt.date]:
    """Days the NYSE is closed all day. One-off closures (a day of mourning, a storm) are not known in advance."""
    def observed(d: dt.date) -> dt.date:
        return d + dt.timedelta({5: -1, 6: 1}.get(d.weekday(), 0))
    new_year = dt.date(year, 1, 1)
    out = {_nth(year, 1, 0, 3), _nth(year, 2, 0, 3), _easter(year) - dt.timedelta(2), _nth(year, 5, 0, -1),
           observed(dt.date(year, 7, 4)), _nth(year, 9, 0, 1), _nth(year, 11, 3, 4), observed(dt.date(year, 12, 25))}
    if new_year.weekday() != 5:  # a Saturday New Year's Day is not moved to the Friday
        out.add(observed(new_year))
    if year >= 2022:
        out.add(observed(dt.date(year, 6, 19)))
    return frozenset(out)


def is_trading_day(day: dt.date) -> bool:
    return day.weekday() < 5 and day not in holidays(day.year)


def sessions_between(start: dt.date, end: dt.date) -> int:
    """Trading days after `start`, up to and including `end`."""
    return sum(is_trading_day(start + dt.timedelta(i)) for i in range(1, (end - start).days + 1))


def trading_years(now: dt.datetime, expiry: dt.date) -> float:
    """Trading time left until an option expires, in years of 252 sessions, counting what is left of today."""
    now = now.astimezone(ET)
    day, left = now.date(), 0.0
    if is_trading_day(day):
        begin = max(now, dt.datetime.combine(day, OPEN, ET))
        left = max(0.0, (dt.datetime.combine(day, close_time(day), ET) - begin) / SESSION)
    return (left + sessions_between(day, expiry)) / 252


def close_time(day: dt.date) -> dt.time:
    """4 pm, or 1 pm on the NYSE's regular early closes."""
    after_thanksgiving = day.month == 11 and day.weekday() == 4 and 23 <= day.day <= 29
    eve = (day.month, day.day) in ((7, 3), (12, 24)) and day.weekday() < 4
    return dt.time(13, 0) if after_thanksgiving or eve else dt.time(16, 0)


def is_open(now: dt.datetime) -> bool:
    now = now.astimezone(ET)
    return is_trading_day(now.date()) and OPEN <= now.time() < close_time(now.date())


def should_start(now: dt.datetime, screens: Path) -> tuple[bool, str]:
    now = now.astimezone(ET)
    day, close = now.date(), dt.datetime.combine(now.date(), close_time(now.date()), ET)
    if not is_trading_day(day):
        return False, "weekend or holiday"
    if (screens / f"{day}.csv").exists():
        return False, f"{day} is already screened"
    if now.time() < START:
        return False, f"{now:%H:%M} ET is before {START:%H:%M}"
    if now > close - LAST_START:
        return False, f"{now:%H:%M} ET is too close to, or after, the {close:%H:%M} close"
    return True, f"{now:%H:%M} ET, market open, {day} not screened yet"


if __name__ == "__main__":
    go, why = should_start(dt.datetime.now(ET), Path(__file__).resolve().parents[1] / "data" / "screens")
    print(f"go={'true' if go else 'false'}")
    print(f"why={why}")
