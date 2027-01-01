import datetime as dt
import json
import math
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import run_spreads as run
from vol_edge import occ, universe
from vol_edge import spreads as ps
from vol_edge.options import ET, years_to_expiry
from vol_edge.pricing import bs_price

CFG = tomllib.loads((Path(__file__).resolve().parents[1] / "config.toml").read_text())
SP = CFG["spreads"]
NOW = dt.datetime(2027, 1, 4, 13, 0, tzinfo=ET)
EXPIRY = dt.date(2027, 2, 5)
R = 0.04


def prices(n=1500, drift=0.0004, vol=0.012, seed=3, last="2027-01-04", start=100.0):
    rng = np.random.default_rng(seed)
    return pd.Series(start * np.exp(np.cumsum(rng.normal(drift, vol, n))), index=pd.bdate_range(end=last, periods=n))


def chain(S, iv=0.45, step=5.0, half=0.05, oi=500, expiry=EXPIRY, now=NOW):
    """Calls and puts priced with one volatility, quoted `half` either side of the model price."""
    t, out = years_to_expiry(expiry, now), {}
    strikes = np.arange(step, 2 * S, step)
    for kind in ("call", "put"):
        mid = np.array([bs_price(kind, S, k, t, R, 0, iv) for k in strikes])
        out[kind] = pd.DataFrame({"strike": strikes, "bid": np.maximum(mid - half, 0), "ask": mid + half, "lastPrice": mid, "openInterest": oi, "impliedVolatility": iv})
    return out["call"], out["put"]


def legs(S=200.0, **k):
    return ps.read_puts(chain(S, **k)[1], S, years_to_expiry(EXPIRY, NOW), R, 0.0)


# ---------- steps 1 and 2 ----------
def test_weekly_closes_take_the_last_session_of_each_week():
    c = pd.Series(range(8), index=pd.to_datetime(["2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-31", "2027-01-04", "2027-01-05"]), dtype=float)
    assert ps.weekly_closes(c).to_dict() == {pd.Timestamp("2026-12-24"): 3, pd.Timestamp("2026-12-31"): 5, pd.Timestamp("2027-01-05"): 7}


def test_average_is_the_mean_of_200_weekly_closes_with_the_week_in_progress():
    c = prices()
    g = ps.chart_reading(c)
    weeks = c.groupby(c.index.to_period("W-FRI")).last()
    assert g["avg"] == pytest.approx(weeks.iloc[-200:].mean()) and g["dist"] == pytest.approx(c.iloc[-1] / weeks.iloc[-200:].mean() - 1)
    assert g["rising"] == (weeks.iloc[-200:].mean() > weeks.iloc[-213:-13].mean())
    assert g["w1"] == pytest.approx(c.iloc[-1] / c.iloc[-6] - 1)
    c.iloc[-5] = 1.0
    assert ps.chart_reading(c)["low"] == c.iloc[-252:-21].min() > 1  # a low made in the last month does not count
    assert ps.chart_reading(c.iloc[-1000:]) is None


def test_weekly_series_line_up_on_a_shared_calendar():
    long, short = ps.chart_reading(prices())["weekly"], ps.chart_reading(prices(1120, seed=5))["weekly"]
    cal = long.index
    a, b = ps.on_weeks(long, cal), ps.on_weeks(short, cal)
    assert a["s"] == 0 and len(a["c"]) == len(cal) == ps.CHART_WEEKS
    assert b["s"] + len(b["c"]) == len(cal) and b["c"][-1] == pytest.approx(short["c"].iloc[-1], rel=1e-3) and b["a"][0] is None


@pytest.mark.parametrize("dist,want", [(-.0501, -1), (-.05, 2), (0, 2), (.10, 2), (.1001, 1), (.25, 1), (.2501, 0)])
def test_stage(dist, want):
    assert ps.stage(dist) == want


def test_closest_to_an_entry_comes_first():
    row = lambda t, dist, w1=-.01, up=False: {"t": t, "dist": dist, "w1": w1, "iv_up": up}
    rows = [row("far", .60), row("broke", -.20), row("close", .12), row("closer", .11, .05, True), row("at", .01), row("bounced", .08, .02),
            row("both", .09, .02, True), row("under", -.06)]
    assert [x["t"] for x in sorted(rows, key=ps.rank_key)] == ["both", "bounced", "at", "closer", "close", "far", "under", "broke"]


def test_share_class_with_the_busiest_options_is_kept():
    u = pd.DataFrame({"yahoo": ["GOOG", "GOOGL", "NVDA", "BRK-A", "BRK-B"], "market_cap": [3.4e12, 3.4e12, 4.9e12, 1.2e12, 1.2e12]})
    kept = ps.one_per_company(u, {"GOOG": 1.6e5, "GOOGL": 4.4e5, "NVDA": 4e6, "BRK-B": 2e4})
    assert list(kept["yahoo"]) == ["NVDA", "GOOGL", "BRK-B"]


# ---------- step 3 ----------
def test_expiry_ends_before_earnings_and_prefers_a_nearby_monthly():
    today, d = dt.date(2027, 1, 4), dt.date
    all_ = [d(2027, 1, 15), d(2027, 1, 22), d(2027, 1, 29), d(2027, 2, 5), d(2027, 2, 12), d(2027, 2, 19)]
    assert ps.pick_expiries(all_, today, None, SP)[0] == d(2027, 2, 5)
    assert ps.pick_expiries(all_, today, d(2027, 1, 28), SP) == [d(2027, 1, 22)]
    assert ps.pick_expiries(all_, today, d(2027, 1, 22), SP) == []  # a report on expiry day is too late
    later = dt.date(2027, 1, 14)
    assert ps.pick_expiries(all_, later, None, SP)[0] == d(2027, 2, 19)  # 36 days, but the monthly


def test_numbers_of_one_spread():
    L, t = legs(), years_to_expiry(EXPIRY, NOW)
    short, long = next(x for x in L if x["k"] == 185), next(x for x in L if x["k"] == 180)
    x = ps.describe(short, long, L, 200, t, R, 0)
    credit = bs_price("put", 200, 185, t, R, 0, .45) - bs_price("put", 200, 180, t, R, 0, .45)
    assert x["c"] == pytest.approx(credit, abs=.006) and x["loss"] == round((5 - x["c"]) * 100) and x["be"] == pytest.approx(185 - x["c"])
    assert x["lo"] == pytest.approx(x["c"] - .10, abs=.011) and x["hi"] == pytest.approx(x["c"] + .10, abs=.011)
    # the odds match a simulation of the same volatility
    end = 200 * np.exp((R - .45 ** 2 / 2) * t + .45 * math.sqrt(t) * np.random.default_rng(0).standard_normal(400_000))
    assert x["pop"] == pytest.approx((end > x["be"]).mean(), abs=.004)
    assert x["full"] == pytest.approx((end > 185).mean(), abs=.004) and x["max"] == pytest.approx((end < 180).mean(), abs=.004)


def test_best_fit_half_and_safer():
    t = years_to_expiry(EXPIRY, NOW)
    found, why = ps.find_spreads(legs(step=2.5), 200, t, R, 0, .45, SP)
    kinds = {x["kind"]: x for x in found}
    assert why == "" and list(kinds) == ["best", "half", "safer"]
    b = kinds["best"]
    assert b["s"] - b["l"] == 5 and abs(b["pop"] - .75) < .025 and b["loss"] <= 500
    assert kinds["half"]["s"] - kinds["half"]["l"] == 2.5 and kinds["half"]["loss"] < .6 * b["loss"]
    assert kinds["safer"]["s"] < b["s"] and b["pop"] + .03 <= kinds["safer"]["pop"] <= SP["safer_pop"] and kinds["safer"]["c"] < b["c"]


def test_limits_on_spreads():
    t = years_to_expiry(EXPIRY, NOW)
    find = lambda L, S=200.0, iv=.45, **k: ps.find_spreads(L, S, t, R, 0, iv, SP | k)
    assert all(x["loss"] <= 250 for x in find(legs(step=2.5), max_loss=250)[0])
    assert find(legs(), max_loss=250) == ([], "none fits")  # only $5 strikes
    assert find(legs(half=1.5)) == ([], "thin") and find(legs(oi=3)) == ([], "thin")
    assert find([]) == ([], "no quotes")
    cheap = find(legs(20.0, step=.5, half=.01), 20.0)[0]  # the width follows the stock's expected move
    assert cheap[0]["s"] - cheap[0]["l"] <= max(1, .6 * 20 * .45 * math.sqrt(t))


def test_puts_without_a_bid_or_above_the_price_are_left_out():
    puts = chain(200.0)[1]
    puts.loc[puts.strike == 150, "bid"] = 0
    got = [x["k"] for x in ps.read_puts(puts, 200, years_to_expiry(EXPIRY, NOW), R, 0)]
    assert 150 not in got and max(got) == 195 and min(got) > 100


def test_stop_price_is_where_closing_costs_twice_the_credit():
    t = years_to_expiry(EXPIRY, NOW)
    x = ps.find_spreads(legs(), 200, t, R, 0, .45, SP)[0][0]
    for days in (7, 14):
        S = ps.stop_price(x, 200, t - days / 365, R, 0)
        assert ps.value_at(x, S, t - days / 365, R, 0) == pytest.approx(2 * x["c"], abs=1e-6) and S < 200
    assert ps.stop_price(x | {"c": 2.6}, 200, t, R, 0) is None  # can't cost $5.20 when the strikes are $5 apart


# ---------- option volumes and the wider list ----------
OCC = "        H12312026      12312026\n\nLMT   2LMT  C000002582000000000000002582\n\nLMT   LMT   A000001319000000234000002927\n\nLMT   LMT   C000013958000000030000014988\nBRKB  BRKB  C000000010000000000000000010\n"


def test_volume_file_counts_each_contract_once_and_skips_flex():
    assert occ.parse_volume(OCC) == {"LMT": (1319 + 234 + 2927 + 13958 + 30 + 14988) // 2, "BRKB": 10}
    assert occ.occ_symbol("BRK-B") == "BRKB"


def test_last_full_month():
    assert occ.last_full_month(dt.date(2027, 2, 3)) == (dt.date(2027, 1, 29), 19)
    assert occ.last_full_month(dt.date(2027, 1, 4), 1) == (dt.date(2026, 11, 30), 20)


def test_volume_is_asked_for_once_a_month_and_survives_an_outage(tmp_path, monkeypatch):
    asked, f = [], tmp_path / "v.csv"
    months = {12: {f"T{i}": 22_000 for i in range(2500)}, 1: {}}
    monkeypatch.setattr(occ, "fetch_volume", lambda day: asked.append(day) or months[day.month])
    v, month = occ.option_volume(dt.date(2027, 1, 4), f, lambda m: None)
    assert v["T7"] == 1000 and month == "2026-12" and occ.option_volume(dt.date(2027, 1, 20), f)[1] == "2026-12" and len(asked) == 1
    assert occ.option_volume(dt.date(2027, 2, 1), f, lambda m: None)[1] == "2026-12"  # January isn't out yet
    monkeypatch.setattr(occ, "fetch_volume", lambda day: 1 / 0)
    assert occ.option_volume(dt.date(2027, 3, 1), f, lambda m: None)[1] == "2026-12"


def test_foreign_listings_are_only_in_the_wider_list(monkeypatch):
    rows = [{"s": "NASDAQ:NVDA", "d": ["NVDA", "NVIDIA", 4.9e12, "NASDAQ", "stock", ["common"]]}, {"s": "NYSE:TSM", "d": ["TSM", "TSMC", 1.6e12, "NYSE", "dr", [""]]},
            {"s": "NASDAQ:METAM", "d": ["METAM", "Meta", 1.5e12, "NASDAQ", "stock", ["preferred"]]}, {"s": "NYSE:JPM/PC", "d": ["JPM/PC", "JPM", 9e11, "NYSE", "stock", ["preferred"]]}]

    class Answer:
        def __init__(self, primary): self.primary = primary
        def raise_for_status(self): pass
        def json(self): return {"data": rows[:1] if self.primary else rows}
    monkeypatch.setattr(universe.requests, "post", lambda url, json, **k: Answer(any(f["left"] == "is_primary" for f in json["filter"])))
    get = lambda **k: list(universe.fetch_universe(3e10, ["stock", "dr"], ["NYSE"], **k)["yahoo"])
    assert get() == ["NVDA"] and get(foreign=True) == ["NVDA", "TSM"]


# ---------- the daily run ----------
class Ticker:
    earnings, dead, empty = {}, set(), set()

    def __init__(self, t): self.t, self.S = t, FakeWorld.last[t]
    @property
    def options(self): return () if self.t in self.dead else ("2027-01-15", "2027-01-22", "2027-01-29", "2027-02-05", "2027-02-19")
    @property
    def calendar(self): return {"Earnings Date": [self.earnings[self.t]] if self.t in self.earnings else []}
    def option_chain(self, e):
        calls, puts = chain(self.S, step=2.5, expiry=dt.date.fromisoformat(e))
        return type("C", (), {"calls": calls, "puts": puts.iloc[:0] if (self.t, e) in self.empty else puts})()


class FakeWorld:
    last = {}


@pytest.fixture
def world(monkeypatch, tmp_path):
    """Forty stocks, all with a rising average, options at 45% volatility, and no network."""
    hist = {f"S{i}": pd.DataFrame({"Close": prices(1500, .0003, .012, seed=100 + i)}) for i in range(60)}
    hist = dict([(t, h) for t, h in hist.items() if ps.chart_reading(h["Close"])["rising"]][:40])
    assert len(hist) == 40
    FakeWorld.last = {t: float(h["Close"].iloc[-1]) for t, h in hist.items()}
    monkeypatch.setattr(Ticker, "earnings", {}); monkeypatch.setattr(Ticker, "dead", set()); monkeypatch.setattr(Ticker, "empty", set())
    uni = pd.DataFrame({"tv_symbol": [f"NYSE:{t}" for t in hist], "ticker": list(hist), "yahoo": list(hist), "name": [f"{t} Corporation" for t in hist], "market_cap": [1e12 - i for i in range(40)]})
    monkeypatch.setattr(run, "load_universe", lambda *a, **k: (uni, "test"))
    monkeypatch.setattr(run.occ, "option_volume", lambda *a, **k: (pd.Series({t: 2e5 if i % 2 else 3e4 for i, t in enumerate(hist)}), "2026-12"))
    monkeypatch.setattr(run.md, "download_history", lambda *a, **k: hist)
    monkeypatch.setattr(run.md.yf, "Ticker", Ticker)
    monkeypatch.setattr(run.time, "sleep", lambda s: None); monkeypatch.setattr(run.md.time, "sleep", lambda s: None)

    class Clock(dt.datetime):
        time_now = NOW
        @classmethod
        def now(cls, tz=None): return cls.time_now
    monkeypatch.setattr(run.dt, "datetime", Clock)
    return tmp_path / "latest.json", list(hist)


def test_daily_run(world):
    out, names = world
    Ticker.earnings = {names[0]: dt.date(2027, 1, 20), names[1]: dt.date(2027, 1, 28)}
    Ticker.empty = {(names[2], "2027-02-05")}
    assert run.main(["--out", str(out)]) == 0
    text = out.read_text()
    j = json.loads(text, parse_constant=lambda c: pytest.fail(f"{c} in the file"))
    rows = {r["t"]: r for r in j["rows"]}
    assert len(rows) == 40 and j["meta"]["live"] is True and j["meta"]["missing"] == {} and j["meta"]["at"] == "2027-01-04T13:00-05:00"
    assert rows[names[0]]["why"] == "earnings" and rows[names[0]]["sp"] == [] and rows[names[0]]["iv_up"] is False
    assert rows[names[1]]["exp"] == "2027-01-22" and rows[names[1]]["sp"]
    assert rows[names[2]]["exp"] == "2027-01-29"  # its first choice was listed but empty
    assert rows[names[3]]["exp"] == "2027-02-05" and rows[names[3]]["iv"] == pytest.approx(45, abs=.5)
    assert [ps.rank_key(r) for r in j["rows"]] == sorted(ps.rank_key(r) for r in j["rows"])
    for r in j["rows"]:
        assert r["wk"]["s"] + len(r["wk"]["c"]) == len(j["meta"]["cal"]) and "rising" not in r
        for x in r["sp"]:
            assert x["loss"] <= 500 and x["l"] < x["s"] < r["price"] and .70 <= x["pop"] <= .85


def test_outside_market_hours(world, monkeypatch):
    out, _ = world
    monkeypatch.setattr(run.dt.datetime, "time_now", dt.datetime(2027, 1, 9, 11, 0, tzinfo=ET))  # a Saturday
    assert run.main(["--out", str(out)]) == 0 and not out.exists()
    assert run.main(["--out", str(out), "--force"]) == 0  # Monday's prices are the last ones, so the clock goes back to that close
    meta = json.loads(out.read_text())["meta"]
    assert meta["live"] is False and meta["at"] == "2027-01-04T15:59-05:00"


def test_an_unplanned_closure_is_not_a_trading_day(world, monkeypatch):
    out, _ = world
    monkeypatch.setattr(run.dt.datetime, "time_now", dt.datetime(2027, 1, 5, 13, 0, tzinfo=ET))  # a weekday, but no bar for it
    assert run.main(["--out", str(out)]) == 0 and not out.exists()


def test_stocks_yahoo_will_not_answer_for_are_named(world):
    out, names = world
    Ticker.dead = {names[5]}
    assert run.main(["--out", str(out)]) == 0
    j = json.loads(out.read_text())
    assert list(j["meta"]["missing"]) == [names[5]] and len(j["rows"]) == 39


def test_a_refusal_keeps_the_last_list(world):
    out, names = world
    out.write_text("yesterday")
    Ticker.dead = set(names)
    with pytest.raises(run.Refused):
        run.main(["--out", str(out)])
    assert out.read_text() == "yesterday"


def test_asking_stops_after_many_refusals_in_a_row():
    y, asked = run.Yahoo(ticker=object, give_up_after=3, pause=0), []

    def no():
        asked.append(1)
        raise RuntimeError("refused")
    for _ in range(3):
        with pytest.raises(RuntimeError):
            y.ask(no)
    n = len(asked)
    with pytest.raises(run.Refused):
        y.ask(no)
    assert len(asked) == n
    y.in_a_row = 2
    assert y.ask(lambda: 7) == 7 and y.in_a_row == 0
