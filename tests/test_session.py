import datetime as dt

import pytest

from vol_edge.session import ET, close_time, is_open, should_start


@pytest.mark.parametrize("day,hour", [("2026-11-27", 13), ("2026-12-24", 13), ("2028-07-03", 13), ("2026-11-20", 16),
                                      ("2026-12-28", 16), ("2025-07-03", 13), ("2025-11-28", 13), ("2026-11-06", 16)])
def test_early_closes(day, hour):
    assert close_time(dt.date.fromisoformat(day)).hour == hour


@pytest.mark.parametrize("utc,go", [
    ("2026-12-28 15:59", False),  # 10:59 am ET, winter
    ("2026-12-28 16:00", True),
    ("2026-12-28 20:45", True),
    ("2026-12-28 20:46", False),
    ("2026-12-28 23:34", False),  # when it used to start
    ("2026-07-07 15:00", True),   # 11 am ET, summer
    ("2026-07-07 19:50", False),
    ("2026-12-24 17:40", True),   # early close at 1 pm ET
    ("2026-12-24 18:10", False),
    ("2026-12-26 17:00", False),  # Saturday
])
def test_window(tmp_path, utc, go):
    now = dt.datetime.fromisoformat(utc).replace(tzinfo=dt.timezone.utc)
    assert should_start(now, tmp_path)[0] is go


def test_one_run_a_day(tmp_path):
    now = dt.datetime(2026, 12, 28, 12, 0, tzinfo=ET)
    (tmp_path / "2026-12-25.csv").touch()
    (tmp_path / "2026-12-28-forced.csv").touch()
    assert should_start(now, tmp_path)[0]
    (tmp_path / "2026-12-28.csv").touch()
    assert not should_start(now, tmp_path)[0]


def test_market_hours():
    assert is_open(dt.datetime(2026, 12, 28, 9, 30, tzinfo=ET)) and not is_open(dt.datetime(2026, 12, 28, 16, 0, tzinfo=ET))


@pytest.mark.parametrize("winter", [True, False])
@pytest.mark.parametrize("delay", range(0, 481, 7))
def test_some_start_lands_in_the_window(tmp_path, winter, delay):
    """The schedule in screen.yml covers any delay from none to eight hours."""
    day = dt.datetime(2026, 12, 28) if winter else dt.datetime(2026, 7, 7)
    starts = [day.replace(hour=h, minute=m, tzinfo=dt.timezone.utc) + dt.timedelta(minutes=delay) for h in range(10, 19) for m in (13, 43)]
    assert any(should_start(s, tmp_path)[0] for s in starts)
