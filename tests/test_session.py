import datetime as dt

import pytest

from vol_edge.session import ET, close_time, holidays, is_open, is_trading_day, sessions_between, should_start, trading_years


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


@pytest.mark.parametrize("year,days", [
    (2025, "01-01 01-20 02-17 04-18 05-26 06-19 07-04 09-01 11-27 12-25"),
    (2026, "01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25"),
    (2027, "01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24"),
    (2028, "01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25"),
])
def test_nyse_holidays(year, days):
    assert sorted(d.isoformat()[5:] for d in holidays(year)) == days.split()


def test_holidays_do_not_start_the_screen(tmp_path):
    good_friday = dt.datetime(2027, 3, 26, 12, 0, tzinfo=ET)
    assert not is_trading_day(good_friday.date()) and not is_open(good_friday) and not should_start(good_friday, tmp_path)[0]


def test_trading_time_left():
    assert sessions_between(dt.date(2026, 12, 24), dt.date(2027, 1, 15)) == 14
    at = lambda h, m: trading_years(dt.datetime(2026, 12, 28, h, m, tzinfo=ET), dt.date(2027, 1, 15)) * 252
    assert at(9, 30) == pytest.approx(14) and at(8, 0) == pytest.approx(14)   # the whole of the 28th is still to come
    assert at(12, 45) == pytest.approx(13.5) and at(17, 0) == pytest.approx(13)
