"""US trading hours: decides whether a scheduled start should run the screen. Standard library only,
so GitHub can ask before it installs anything.

GitHub starts scheduled jobs hours late, by an amount that changes daily. The workflow therefore asks for
many early starts, and the first one that lands inside the window does the day's screen.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
OPEN = dt.time(9, 30)
START = dt.time(11, 0)      # bid-ask spreads are widest early in the session
LAST_START = dt.timedelta(minutes=15)  # before the close


def close_time(day: dt.date) -> dt.time:
    """4 pm, or 1 pm on the NYSE's regular early closes. Full holidays are caught later: no price bar for the day."""
    after_thanksgiving = day.month == 11 and day.weekday() == 4 and 23 <= day.day <= 29
    eve = (day.month, day.day) in ((7, 3), (12, 24)) and day.weekday() < 4
    return dt.time(13, 0) if after_thanksgiving or eve else dt.time(16, 0)


def is_open(now: dt.datetime) -> bool:
    now = now.astimezone(ET)
    return now.weekday() < 5 and OPEN <= now.time() < close_time(now.date())


def should_start(now: dt.datetime, screens: Path) -> tuple[bool, str]:
    now = now.astimezone(ET)
    day, close = now.date(), dt.datetime.combine(now.date(), close_time(now.date()), ET)
    if now.weekday() >= 5:
        return False, "weekend"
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
