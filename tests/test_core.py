import datetime as dt
import math

import numpy as np
import pandas as pd
import pytest

from vol_edge.options import ET, atm_quote, choose_expiry, is_monthly, rank_expiries
from vol_edge.pricing import bs_price, implied_vol
from vol_edge.scorecard import load_logbook, score, summarise, upsert
from vol_edge.volatility import (auto_weights, forecast_volatility, nearest_rank, pine_round,
                                 realised_vol_between)


def gbm(sigma=0.30, n=600, seed=1, s0=100.0):
    rng = np.random.default_rng(seed)
    rets = rng.normal(0, sigma / math.sqrt(252), n)
    idx = pd.bdate_range("2024-01-02", periods=n + 1)
    return pd.Series(s0 * np.exp(np.concatenate([[0], np.cumsum(rets)])), index=idx)


# ---------- pricing ----------
@pytest.mark.parametrize("sigma", [0.08, 0.2, 0.45, 1.2])
@pytest.mark.parametrize("kind", ["call", "put"])
def test_implied_vol_round_trip(kind, sigma):
    S, K, t, r, q = 100, 104, 35 / 365, 0.04, 0.01
    p = bs_price(kind, S, K, t, r, q, sigma)
    assert implied_vol(kind, p, S, K, t, r, q) == pytest.approx(sigma, abs=1e-5)


def test_put_call_parity():
    S, K, t, r, q, s = 100, 95, 0.25, 0.05, 0.02, 0.3
    c, p = bs_price("call", S, K, t, r, q, s), bs_price("put", S, K, t, r, q, s)
    assert c - p == pytest.approx(S * math.exp(-q * t) - K * math.exp(-r * t), abs=1e-9)


def test_implied_vol_rejects_impossible_prices():
    assert math.isnan(implied_vol("call", 0.0, 100, 100, 0.1, 0.04, 0))
    assert math.isnan(implied_vol("call", 150.0, 100, 100, 0.1, 0.04, 0))  # above the stock price


# ---------- volatility (must match the Pine indicator) ----------
def test_pine_round_rounds_half_up():
    assert pine_round(2.5) == 3 and pine_round(3.5) == 4 and pine_round(2.49) == 2


@pytest.mark.parametrize("dte,expected", [(4, (50, 30, 15, 5)), (15, (50, 30, 15, 5)),
                                          (16, (25, 40, 25, 10)), (33, (25, 40, 25, 10)),
                                          (44, (25, 40, 25, 10)), (45, (10, 25, 40, 25)),
                                          (131, (10, 25, 40, 25)), (132, (5, 15, 30, 50))])
def test_auto_weight_buckets(dte, expected):
    assert auto_weights(dte) == expected


def test_nearest_rank():
    assert nearest_rank([5, 1, 3, 2, 4], 50) == 3
    assert nearest_rank([5, 1, 3, 2, 4], 25) == 2
    assert nearest_rank([1, 2, 3, 4], 75) == 3


def test_forecast_recovers_true_volatility():
    fc = forecast_volatility(gbm(0.30, n=800), dte=35)
    assert fc is not None
    assert 22 < fc.forecast < 38
    assert fc.normal_low <= fc.normal_median <= fc.normal_high


def test_forecast_matches_manual_formula():
    close = gbm(0.25, n=600, seed=7)
    fc = forecast_volatility(close, dte=33, pull=0.25)
    w = (25, 40, 25, 10)
    weighted = sum(a * fc.hv[b] for a, b in zip(w, (10, 20, 60, 250))) / 100
    assert fc.forecast == pytest.approx(0.75 * weighted + 0.25 * fc.normal_median)


def test_jump_cap_reduces_spike():
    close = gbm(0.20, n=600, seed=3)
    close.iloc[-5:] = close.iloc[-5:] * 1.30  # one +30% jump five days ago
    raw = forecast_volatility(close, dte=10)
    capped = forecast_volatility(close, dte=10, cap_k=3.0)
    assert capped.hv[10] < raw.hv[10]


def test_not_enough_history():
    assert forecast_volatility(gbm(n=100), dte=30) is None


# ---------- options ----------
def test_choose_expiry_avoids_earnings():
    today = dt.date(2026, 12, 21)
    exps = [today + dt.timedelta(days=d) for d in (4, 18, 25, 32, 39, 46, 60, 90)]
    # +25 days is Fri 15 Jan 2027, the monthly expiry: preferred over the closer-to-35 weekly
    best, _ = choose_expiry(exps, today, None, 35, 21, 60)
    assert best == dt.date(2027, 1, 15) and is_monthly(best)
    ranked, _ = rank_expiries(exps, today, None, 35, 21, 60)
    assert [(e - today).days for e in ranked] == [25, 32, 39, 46, 60]
    # earnings on day 30 leaves only day 25; on day 22 it removes every candidate
    best, _ = choose_expiry(exps, today, today + dt.timedelta(days=30), 35, 21, 60)
    assert (best - today).days == 25
    best, why = choose_expiry(exps, today, today + dt.timedelta(days=22), 35, 21, 60)
    assert best is None and "earnings" in why
    # no monthly in the window: fall back to the closest weekly
    weeklies = [today + dt.timedelta(days=d) for d in (32, 39, 46)]
    best, _ = choose_expiry(weeklies, today, None, 35, 21, 60)
    assert (best - today).days == 32
    assert is_monthly(dt.date(2027, 3, 19)) and is_monthly(dt.date(2026, 4, 2)) is False
    assert is_monthly(dt.date(2027, 3, 25)) is False


def _chain(S, sigma, expiry, now, r=0.04, q=0.0, spread=0.02):
    from vol_edge.options import years_to_expiry
    t = years_to_expiry(expiry, now)
    strikes = np.arange(80, 121, 2.5)
    calls, puts = [], []
    for K in strikes:
        for kind, out in (("call", calls), ("put", puts)):
            p = bs_price(kind, S, K, t, r, q, sigma)
            out.append({"strike": K, "bid": p * (1 - spread / 2), "ask": p * (1 + spread / 2),
                        "lastPrice": p, "openInterest": 500, "impliedVolatility": sigma})
    return pd.DataFrame(calls), pd.DataFrame(puts)


def test_atm_quote_recovers_iv():
    now = dt.datetime(2026, 12, 21, 14, 45, tzinfo=ET)
    expiry = dt.date(2027, 1, 22)
    calls, puts = _chain(101.3, 0.24, expiry, now)
    quote, why = atm_quote(calls, puts, 101.3, expiry, now, 0.04, 0.0)
    assert why == ""
    assert quote.iv == pytest.approx(24.0, abs=0.3)
    assert -0.6 < quote.put_delta < -0.4
    assert quote.rel_spread == pytest.approx(0.02, abs=1e-6)


def test_atm_quote_needs_bid_ask_unless_allowed():
    now = dt.datetime(2026, 12, 21, 14, 45, tzinfo=ET)
    expiry = dt.date(2027, 1, 22)
    calls, puts = _chain(100, 0.3, expiry, now)
    calls[["bid", "ask"]] = 0.0
    puts[["bid", "ask"]] = 0.0
    assert atm_quote(calls, puts, 100, expiry, now, 0.04, 0.0)[0] is None
    quote, _ = atm_quote(calls, puts, 100, expiry, now, 0.04, 0.0, allow_last_price=True)
    assert quote.stale and quote.iv == pytest.approx(30.0, abs=0.5)


# ---------- logbook / scorecard ----------
def test_logbook_upsert_and_score(tmp_path):
    close = gbm(0.30, n=300, seed=11)
    entry = close.index[-40]
    expiry = close.index[-10]
    rows = pd.DataFrame([{"data_date": entry.date().isoformat(), "ticker": "XYZ",
                          "expiry": expiry.date().isoformat(), "dte": 30, "spot": 100, "iv": 20.0,
                          "forecast": 29.0, "forecast_capped": 28.0, "edge": 9.0, "edge_capped": 8.0,
                          "signal": "cheap", "robust": True}])
    book = upsert(load_logbook(tmp_path / "log.csv"), rows)
    book = upsert(book, rows)  # same day re-run replaces, not duplicates
    assert len(book) == 1
    scored = score(book, {"XYZ": pd.DataFrame({"Close": close})}, close.index[-1])
    vol, n = realised_vol_between(close, entry, expiry)
    assert scored.loc[0, "realised"] == pytest.approx(round(vol, 2))
    assert n == 30
    s = summarise(scored)
    assert s["scored"] == 1 and s["cheap_n"] == 1
    assert "corrected_mae" not in s  # logged before the corrected forecast existed
    s = summarise(scored.assign(corrected=vol + 1))
    assert s["corrected_mae"] == pytest.approx(1, abs=.01) and s["corrected_closer_pct"] == (100 if abs(20 - vol) > 1 else 0)
