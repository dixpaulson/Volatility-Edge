"""Put credit spreads: which stocks fit the checklist, how close each one is to an entry, and which spreads to look at.

Step 1 picks the stocks: large, busy options, implied volatility in range, and a 200-week average that is rising.
Step 2 ranks them by how close the price is to that average. Step 3 finds spreads that fit the limits in config.toml
and works out what each one makes or loses.

Nothing here talks to the network. run_spreads.py does the downloading.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd

from .options import _mid, is_monthly
from .pricing import bs_price, implied_vol, ncdf

WEEKS = 200            # the average on the weekly chart that counts as support
SLOPE_WEEKS = 13       # it is rising if it is higher than this many weeks ago
CHART_WEEKS = 260
AT = (-0.05, 0.10)     # at support: from 5% below the average to 10% above it
NEAR = 0.25            # getting close: up to 25% above it
IV_HIGH = 70           # implied volatility above this share of the past year's readings counts as raised
BEST, HALF, SAFER = "best", "half", "safer"


# ---------- step 1 and 2: the chart ----------
def weekly_closes(close: pd.Series) -> pd.Series:
    """The last close of each week, dated by the day it was made. The current week counts, as on TradingView."""
    week = close.index.to_period("W-FRI")
    last = ~pd.Series(week).duplicated(keep="last").to_numpy()
    return close[last]


def chart_reading(close: pd.Series) -> dict | None:
    """Where the price stands against its 200-week average. None without four years of history."""
    close = close.dropna()
    weeks = weekly_closes(close)
    if len(weeks) < WEEKS + SLOPE_WEEKS:
        return None
    avg, price = weeks.rolling(WEEKS).mean(), float(close.iloc[-1])

    def rising(days: int, back: int) -> bool:
        m = close.rolling(days).mean()
        return bool(m.iloc[-1] > m.iloc[-1 - back])
    earlier = close.iloc[-252:-21]  # leaves out the last month, so a fresh low is not its own support
    return {"price": price, "avg": float(avg.iloc[-1]), "dist": price / float(avg.iloc[-1]) - 1,
            "rising": bool(avg.iloc[-1] > avg.iloc[-1 - SLOPE_WEEKS]),
            "w1": price / float(close.iloc[-6]) - 1, "m1": price / float(close.iloc[-22]) - 1,
            "up": [rising(20, 5), rising(50, 10), rising(200, 20)],
            "low": float(earlier.min()), "low_on": earlier.idxmin().date().isoformat(),
            "weekly": pd.DataFrame({"c": weeks, "a": avg}).iloc[-CHART_WEEKS:]}


def on_weeks(weekly: pd.DataFrame, cal: pd.DatetimeIndex) -> dict:
    """Weekly closes and averages as the site stores them: s = position of the first week on the calendar."""
    sig = lambda x: None if x != x else float(f"{x:.4g}")
    w = weekly.reindex(cal.union(weekly.index)).ffill().reindex(cal)
    k = cal.get_loc(w["c"].first_valid_index())
    return {"s": int(k), "c": [sig(x) for x in w["c"].iloc[k:]], "a": [sig(x) for x in w["a"].iloc[k:]]}


def stage(dist: float) -> int:
    """2 at support, 1 getting close, 0 still far above, -1 below support."""
    return 2 if AT[0] <= dist <= AT[1] else 1 if AT[1] < dist <= NEAR else 0 if dist > NEAR else -1


def rank_key(row: dict) -> tuple:
    """Closest to an entry first. At support, a stock whose price has turned up and whose IV is raised leads."""
    s = stage(row["dist"])
    signs = (row["w1"] > 0) + bool(row.get("iv_up")) if s == 2 else 0
    return (-s, -signs, abs(row["dist"]))


def one_per_company(uni: pd.DataFrame, volume: dict[str, float]) -> pd.DataFrame:
    """Share classes of one company carry the same market value. Keep the class with the busiest options."""
    order = uni.assign(_v=[volume.get(t, 0.0) for t in uni["yahoo"]]).sort_values("_v", ascending=False, kind="stable")
    return order.drop_duplicates("market_cap").drop(columns="_v").sort_values("market_cap", ascending=False)


# ---------- step 3: the option chain ----------
def pick_expiries(expiries: list[dt.date], today: dt.date, earnings: dt.date | None, cfg: dict) -> list[dt.date]:
    """Expiries about a month away that end before the next earnings report, best first.

    Closest to the target wins, except that a monthly expiry within ten days of it goes first: it is the busiest.
    """
    days = lambda e: (e - today).days
    fits = [e for e in expiries if cfg["min_dte"] <= days(e) <= cfg["max_dte"] and not (earnings and today <= earnings <= e)]
    gap = lambda e: abs(days(e) - cfg["target_dte"])
    return sorted(fits, key=lambda e: (not (is_monthly(e) and gap(e) <= 10), gap(e), e))


def read_puts(puts: pd.DataFrame, S: float, t: float, r: float, q: float) -> list[dict]:
    """Puts below the price that have a bid and an ask, with the implied volatility of each mid price."""
    out = []
    for p in puts.sort_values("strike").itertuples():
        K = float(p.strike)
        mid, _, _ = _mid(p.bid, p.ask, None, False)
        if not (0.5 * S < K < S) or mid != mid:
            continue
        iv = implied_vol("put", mid, S, K, t, r, q)
        if iv == iv:
            oi = getattr(p, "openInterest", 0)
            out.append({"k": K, "bid": float(p.bid), "ask": float(p.ask), "mid": mid, "iv": iv, "oi": float(oi) if oi == oi else 0.0})
    return out


def chance_above(level: float, S: float, t: float, r: float, q: float, iv: float) -> float:
    """Chance, at the option's own implied volatility, that the stock finishes above `level`."""
    sd = iv * math.sqrt(t)
    return ncdf((math.log(S / level) + (r - q) * t - sd * sd / 2) / sd)


def _iv_at(level: float, legs: list[dict]) -> float:
    return float(np.interp(level, [x["k"] for x in legs], [x["iv"] for x in legs]))


def describe(short: dict, long: dict, legs: list[dict], S: float, t: float, r: float, q: float) -> dict:
    """What one spread pays, risks and needs. Prices are per share, like the quotes. `loss` is per contract."""
    width, credit = short["k"] - long["k"], round(short["mid"] - long["mid"], 2)
    even = short["k"] - credit
    return {"s": short["k"], "l": long["k"], "c": credit, "lo": round(short["bid"] - long["ask"], 2),
            "hi": round(short["ask"] - long["bid"], 2), "be": even, "loss": round((width - credit) * 100),
            "oi": min(short["oi"], long["oi"]), "pop": chance_above(even, S, t, r, q, _iv_at(even, legs)),
            "full": chance_above(short["k"], S, t, r, q, short["iv"]),
            "max": 1 - chance_above(long["k"], S, t, r, q, long["iv"]), "ivs": short["iv"], "ivl": long["iv"]}


def value_at(spread: dict, S: float, t: float, r: float, q: float) -> float:
    """Cost to close the spread if the stock is at S with `t` years left and volatility unchanged."""
    return bs_price("put", S, spread["s"], t, r, q, spread["ivs"]) - bs_price("put", S, spread["l"], t, r, q, spread["ivl"])


def stop_price(spread: dict, S: float, t_left: float, r: float, q: float, times: float = 2.0) -> float | None:
    """Stock price at which closing costs `times` the credit, with `t_left` years to go."""
    target = times * spread["c"]
    if t_left <= 0 or target >= (spread["s"] - spread["l"]) * math.exp(-r * t_left):
        return None  # a narrow, rich spread can never cost that much before expiry
    lo, hi = spread["l"] * 0.5, S * 1.5
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if value_at(spread, mid, t_left, r, q) > target else (lo, mid)
    return (lo + hi) / 2


def find_spreads(legs: list[dict], S: float, t: float, r: float, q: float, iv: float, cfg: dict) -> tuple[list[dict], str]:
    """Up to three spreads from one expiry, or none and the reason.

    best: the widest the limits allow, closest to the middle of the probability range, cheapest to trade.
    half: the same idea at half that width or less, for half the risk.
    safer: as wide as the best one, further below the price. It pays less and wins more often.

    Wider is better only because two legs cost the same to trade however far apart they are. A spread wider than
    `max_width_moves` of the stock's expected move starts to behave like a naked put, so that is the other limit.
    """
    lo, hi = cfg["pop"]
    widest = min(cfg["max_width"], max(1.0, cfg["max_width_moves"] * S * iv * math.sqrt(t)))
    ok, seen, thin = [], 0, 0
    for i, short in enumerate(legs):
        for long in legs[:i]:
            if short["k"] - long["k"] > widest + 1e-9:
                continue
            x = describe(short, long, legs, S, t, r, q)
            if x["c"] <= 0 or not lo <= x["pop"] <= cfg["safer_pop"]:
                continue
            seen += 1
            if x["loss"] > cfg["max_loss"] or x["c"] < cfg["min_credit"]:
                continue
            if x["lo"] < cfg["min_fill"] * x["c"] or x["oi"] < cfg["min_open_interest"]:
                thin += 1
                continue
            ok.append(x | {"w": round(x["s"] - x["l"], 2)})
    fits = [x for x in ok if x["pop"] <= hi]
    if not fits:
        return [], "thin" if thin else "none fits" if seen else "no quotes"

    def miss(x: dict, aim: float) -> float:  # points of probability away from the aim, plus the cost of trading it
        return 100 * abs(x["pop"] - aim) + 20 * (x["c"] - x["lo"]) / x["c"]
    top, middle = max(x["w"] for x in fits), (lo + hi) / 2
    best = min((x for x in fits if x["w"] == top), key=lambda x: miss(x, middle))
    out = [best | {"kind": BEST}]
    small = [x for x in fits if x["w"] <= top / 2]
    if small:
        w = max(x["w"] for x in small)
        out.append(min((x for x in small if x["w"] == w), key=lambda x: miss(x, middle)) | {"kind": HALF})
    safe = [x for x in ok if x["w"] == top and x["s"] < best["s"] and x["pop"] >= best["pop"] + 0.03]
    if safe:
        out.append(min(safe, key=lambda x: miss(x, cfg["safer_pop"] - 0.03)) | {"kind": SAFER})
    return out, ""
