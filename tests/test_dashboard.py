import datetime as dt
import math

import numpy as np
import pandas as pd
import pytest

from dashboard import build as B
from dashboard import sentiment as S
from dashboard import trend as T
from dashboard import value as V
from vol_edge.volatility import corrected_forecast


def walk(n, seed=0, drift=0.0004, vol=0.015, start=100.0):
    rng = np.random.default_rng(seed)
    return start * np.exp(np.cumsum(rng.normal(drift, vol, n)))


# ---------- EMAs and crosses ----------
def test_ema_starts_at_simple_average_like_tradingview():
    x = np.array([1, 2, 3, 4, 5, 6], float)
    e = T.ema(x, 3)
    assert np.isnan(e[:2]).all() and e[2] == pytest.approx(2.0)
    assert e[3] == pytest.approx(0.5 * 4 + 0.5 * 2) and e[4] == pytest.approx(0.5 * 5 + 0.5 * 3)


def test_crosses_match_a_plain_loop():
    c = walk(3000, 3, drift=0.0, vol=0.02)
    d = T.ema(c, 50) - T.ema(c, 200)
    want = [(i, 1 if d[i] > 0 else -1) for i in range(200, len(c)) if (d[i] > 0) != (d[i - 1] > 0)]
    assert T.crosses(c) == want and len(want) > 3


def test_sessions_to_cross_matches_stepping_forward():
    rng = np.random.default_rng(1)
    hits = 0
    for f, s, p in rng.uniform(80, 120, (400, 3)):
        eta, a, b, k = T.sessions_to_cross(f, s, p), f, s, 0
        while k < 3000 and (a - b) * (f - s) > 0:
            k, a, b = k + 1, a + (p - a) * 2 / 51, b + (p - b) * 2 / 201
        crossed = (a - b) * (f - s) <= 0
        assert (eta is not None) == crossed
        if crossed:
            hits += 1
            assert k - 1 <= eta <= k + 1e-9
    assert hits > 50


# ---------- 2,500-day lines ----------
def test_channel_matches_a_direct_fit_and_never_looks_ahead():
    c = walk(3200, 5)
    ch = T.rolling_channel(c)
    for end in (999, 1500, 2499, 2700, 3199):
        w = np.log(c[max(0, end - 2499): end + 1])
        x = np.arange(len(w))
        b, a = np.polyfit(x, w, 1)
        res = w - (a + b * x)
        assert ch["z"][end] == pytest.approx(res[-1] / res.std(), abs=1e-7)
    assert np.isnan(ch["z"][998])
    assert T.rolling_channel(c[:2800])["z"][2700] == pytest.approx(ch["z"][2700])


def test_flat_bands_are_plain_mean_and_deviation():
    c = walk(2600, 6)
    fl = T.rolling_flat(c)
    w = c[-2500:]
    assert fl["z"][-1] == pytest.approx((c[-1] - w.mean()) / w.std())


def test_line_reading_reports_crossing_and_approach():
    z = np.concatenate([np.full(40, 1.5), [1.8, 1.9, 2.05, 2.1]])
    r = T.line_reading(z, lambda k: 100 + k, 102.1)
    assert r["cross"] == {"k": 2, "dir": 1, "ago": 1} and r["next"]["k"] == 3 and not r["closing"]
    z = np.concatenate([np.full(40, -1.2), [-1.4, -1.6, -1.8]])
    r = T.line_reading(z, lambda k: 100 + k, 98.2)
    assert r["cross"] is None and r["next"]["k"] == -2 and r["closing"]


# ---------- headlines ----------
@pytest.mark.parametrize("title,sign", [
    ("Morgan Stanley Adjusts Price Target on American Tower to $225 From $220", 1),
    ("Goldman Sachs Adjusts Amphenol Price Target to $109 From $122", -1),
    ("Cintas beats Q2 estimates, raises fiscal 2027 guidance", 1),
    ("Baird Downgrades Fastenal to Neutral, Price Target is $56", -1),
    ("Applied Materials Sinks 7% on Unanimous China Chip Curbs", -1),
    ("Eaton Schedules Annual Meeting", 0)])
def test_tone_sign(title, sign):
    s = S.tone(title)
    assert (s > .1) - (s < -.1) == sign


def test_headline_must_name_the_company():
    lin, jpm, tgt = S.matcher("LIN", "Linde plc"), S.matcher("JPM", "JPMorgan Chase & Co."), S.matcher("TGT", "Target Corporation")
    assert S.is_about("LIN", lin, "BMO Capital Adjusts Price Target on Linde to $550 From $540")
    assert not S.is_about("JPM", jpm, "Illinois Tool Works Shares Fall After JPMorgan Downgrade")
    assert S.is_about("JPM", jpm, "Jefferies Adjusts Price Target on JPMorgan to $340 From $330")
    assert not S.is_about("TGT", tgt, "Jefferies Adjusts Price Target on Gilead Sciences to $197 From $196")


def test_calls_are_read_from_headlines():
    items = [{"title": "Citigroup Adjusts Price Target on Sherwin-Williams to $410 From $370", "providerPublishTime": 1},
             {"title": "Baird Downgrades Sherwin-Williams to Neutral, Price Target is $356", "providerPublishTime": 2}]
    a, b = S.calls_from_headlines("SHW", "The Sherwin-Williams Company", items)
    assert (a["firm"], a["currentPriceTarget"], a["priorPriceTarget"]) == ("Citigroup", 410, 370)
    assert (b["action"], b["toGrade"], b["currentPriceTarget"]) == ("down", "Neutral", 356)


# ---------- earnings ----------
def quote(e0, e1, prev, end="2026-12-31", r0=110e9, r1=120e9, rprev=100e9, ttm=108e9, cur="USD"):
    est = lambda avg, ago=None: {"avg": avg, "yearAgoEps": ago, "earningsCurrency": cur}
    rev = lambda avg, ago=None: {"avg": avg, "yearAgoRevenue": ago}
    return {"financialData": {"totalRevenue": ttm, "financialCurrency": cur},
            "earningsTrend": {"trend": [{"period": "0y", "endDate": end, "earningsEstimate": est(e0, prev), "revenueEstimate": rev(r0, rprev)},
                                        {"period": "+1y", "endDate": "2027-12-31", "earningsEstimate": est(e1), "revenueEstimate": rev(r1)}]}}


def statements(eps, shares=1e9):
    return {"income_y": {"DilutedEPS": eps, "NormalizedIncome": {d: v * shares for d, v in eps.items()},
                         "DilutedAverageShares": {d: shares for d in eps}}}


EPS = {"2022-12-31": 4.0, "2023-12-31": 5.0, "2024-12-31": 6.0, "2025-12-31": 7.0}


def test_past_eps_is_scaled_to_the_analysts_basis():
    p = V.earnings_path(quote(8.4, 9.0, 7.7), statements(EPS), {"USD": 1}, dt.date(2026, 12, 25), False)
    assert dict((d.year, round(v, 3)) for d, v in p["path"]) == {2022: 4.4, 2023: 5.5, 2024: 6.6, 2025: 7.7, 2026: 8.4, 2027: 9.0}
    assert p["ntm"] == pytest.approx(9.0, abs=.02) and p["spike"] is None


def test_one_time_gain_is_kept_out_of_the_trend():
    p = V.earnings_path(quote(20.0, 10.0, 7.0), statements(EPS), {"USD": 1}, dt.date(2026, 12, 25), False)
    assert p["spike"][1] == 20.0 and dict(p["path"])[dt.date(2026, 12, 31)] == pytest.approx(math.sqrt(70))


def test_year_just_reported_moves_the_label_forward():
    q = quote(20.0, 30.0, 12.0, end="2026-10-31", ttm=100.2e9)
    p = V.earnings_path(q, statements({}), {"USD": 1}, dt.date(2026, 12, 25), False)
    assert p["fy0"] == "2027-10-31" and 20 < p["ntm"] < 22


def test_usual_pe_uses_what_the_next_year_earned():
    days = pd.bdate_range("2021-12-31", "2026-12-24")
    path = [(dt.date(y, 12, 31), v) for y, v in ((2022, 4.0), (2023, 5.0), (2024, 6.0), (2025, 7.0), (2026, 8.0), (2027, 9.0))]
    x, y = [d.toordinal() for d, _ in path], [v for _, v in path]
    price = pd.Series([20 * np.interp(d.toordinal() + 365, x, y) for d in days.date], index=days)
    b = V.pe_band(path, price)
    assert b["lo"] == pytest.approx(20, abs=.01) and b["hi"] == pytest.approx(20, abs=.01)


def test_implausibly_small_short_interest_is_treated_as_missing():
    bad = S.short_reading({"defaultKeyStatistics": {"shortPercentOfFloat": 0.0, "sharesShort": 43971, "sharesShortPriorMonth": 63115}})
    good = S.short_reading({"defaultKeyStatistics": {"shortPercentOfFloat": .0114, "sharesShort": 110, "sharesShortPriorMonth": 100}})
    assert bad["pct"] is None and bad["score"] is None and bad["chg"] is None
    assert good["pct"] == .0114 and good["chg"] == .1
    news, an = {"n": 10, "tone": -20}, {"score": 40}
    assert S.blend(news, an, bad) == round((.40 * -20 + .45 * 40) / .85)


def test_corrected_forecast_comes_back_down_for_volatile_stocks_only():
    assert corrected_forecast(26, 26) == pytest.approx(26, rel=.01)
    assert corrected_forecast(60, 50) == pytest.approx(51.1, abs=.3) and corrected_forecast(84, 82) < 77
    assert corrected_forecast(16, 16) > 16


def test_options_readings_add_the_correction_and_the_bid_ask_cost(tmp_path):
    head = "ticker,status,expiry,dte,iv,forecast,forecast_capped,edge,edge_capped,signal,robust,iv_pctile,rel_spread,open_interest,hv_short"
    row = "X,ok,2027-01-15,22,30,41.28,39.14,11.28,9.14,cheap,True,20,0.04,5000,37"
    (tmp_path / "2026-12-24.csv").write_text(f"{head}\n{row}\n")
    (tmp_path / "2026-12-28.csv").write_text(f"{head},corrected_iv,iv_buy,iv_sell,quoted_at\n{row.replace('X,', 'Y,', 1)},35.5,30.7,29.3,2026-12-28T13:05-05:00\n")
    r = B.options_readings(tmp_path, dt.date(2026, 12, 29))
    assert r["X"]["fcc"] == pytest.approx(corrected_forecast(41.28, 39.14) * math.sqrt(14 / 252 / (22 / 365))) and not r["X"]["live"]
    assert r["X"]["buy"] == pytest.approx(30.6) and r["X"]["sell"] == pytest.approx(29.4)
    assert (r["Y"]["fcc"], r["Y"]["buy"], r["Y"]["sell"], r["Y"]["live"]) == (35.5, 30.7, 29.3, True)


def test_stocks_that_left_the_list_stay_in_the_record(tmp_path):
    f = tmp_path / "members.csv"
    assert B.left_the_list(f, ["A"], dt.date(2027, 1, 4)) == []
    f.write_text("t,first,latest\nA,2026-12-24,2027-01-04\nGONE,2026-12-24,2026-12-30\nOLD,2024-01-02,2025-06-01\n")
    assert B.left_the_list(f, ["A"], dt.date(2027, 1, 4)) == ["GONE"]


def test_prices_are_stored_from_the_first_close():
    cal = pd.bdate_range("2026-12-01", periods=6)
    c = B.on_calendar(pd.Series([10.0, 11.123456, 12.0], index=[cal[2], cal[3], cal[5]]), cal)
    assert c == {"s": 2, "c": [10.0, 11.123, 11.123, 12.0]}
