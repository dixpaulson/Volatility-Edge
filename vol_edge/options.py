"""Choosing an expiry and measuring at-the-money implied volatility from an option chain."""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import pandas as pd

from .pricing import bs_delta, implied_vol

ET = ZoneInfo("America/New_York")


def choose_expiry(expiries, today: dt.date, earnings: dt.date | None,
                  target_dte: int, min_dte: int, max_dte: int) -> tuple[dt.date | None, str]:
    """Pick the expiry closest to `target_dte` inside [min_dte, max_dte] that ends before earnings.

    Returns (expiry, "") or (None, reason).
    """
    cands = [e for e in expiries if min_dte <= (e - today).days <= max_dte]
    if not cands:
        return None, "no expiry in DTE window"
    if earnings is not None and earnings >= today:
        before = [e for e in cands if e < earnings]
        if not before:
            return None, "earnings inside every candidate expiry"
        cands = before
    best = min(cands, key=lambda e: (abs((e - today).days - target_dte), e))
    return best, ""


def years_to_expiry(expiry: dt.date, now: dt.datetime) -> float:
    close = dt.datetime.combine(expiry, dt.time(16, 0), tzinfo=ET)
    secs = (close - now.astimezone(ET)).total_seconds()
    return max(secs, 0.0) / (365.0 * 86400.0)


@dataclass
class AtmQuote:
    expiry: dt.date
    dte: int
    t_years: float
    forward: float
    strike: float             # strike nearest the forward (used for the trade-size estimate)
    iv: float                 # at-the-money IV in %, interpolated to the forward
    call_iv: float
    put_iv: float
    call_mid: float
    put_mid: float
    put_delta: float
    rel_spread: float         # worst (ask-bid)/mid of the legs used
    open_interest: float      # call + put open interest at the nearest strike
    yahoo_iv: float           # Yahoo's own IV field (average of call & put), for reference
    stale: bool               # True if last-trade prices were used because bid/ask were empty


def _side(df: pd.DataFrame, prefix: str) -> pd.DataFrame:
    cols = {"bid": f"{prefix}_bid", "ask": f"{prefix}_ask", "lastPrice": f"{prefix}_last",
            "openInterest": f"{prefix}_oi", "impliedVolatility": f"{prefix}_yiv"}
    keep = ["strike"] + [c for c in cols if c in df.columns]
    return df[keep].rename(columns=cols)


def _mid(bid, ask, last, allow_last: bool):
    if bid is not None and ask is not None and bid > 0 and ask > 0 and ask >= bid:
        m = 0.5 * (bid + ask)
        return m, (ask - bid) / m, False
    if allow_last and last is not None and last > 0:
        return float(last), math.nan, True
    return math.nan, math.nan, False


def atm_quote(calls: pd.DataFrame, puts: pd.DataFrame, S: float, expiry: dt.date,
              now: dt.datetime, r: float, q: float, allow_last_price: bool = False) -> tuple[AtmQuote | None, str]:
    """At-the-money IV from a chain, interpolating between the two strikes around the forward."""
    if calls is None or puts is None or calls.empty or puts.empty:
        return None, "empty option chain"
    t = years_to_expiry(expiry, now)
    if t <= 0:
        return None, "expired"
    F = S * math.exp((r - q) * t)
    chain = _side(calls, "c").merge(_side(puts, "p"), on="strike", how="inner")
    if chain.empty:
        return None, "no strikes with both a call and a put"

    rows = []
    for _, row in chain.iterrows():
        K = float(row["strike"])
        cm, cs, cstale = _mid(row.get("c_bid"), row.get("c_ask"), row.get("c_last"), allow_last_price)
        pm, ps, pstale = _mid(row.get("p_bid"), row.get("p_ask"), row.get("p_last"), allow_last_price)
        civ = implied_vol("call", cm, S, K, t, r, q) if cm == cm else math.nan
        piv = implied_vol("put", pm, S, K, t, r, q) if pm == pm else math.nan
        ivs = [x for x in (civ, piv) if x == x]
        if not ivs:
            continue
        rows.append(dict(K=K, iv=sum(ivs) / len(ivs), civ=civ, piv=piv, cm=cm, pm=pm,
                         spread=max([x for x in (cs, ps) if x == x], default=math.nan),
                         oi=float((row.get("c_oi") or 0) + (row.get("p_oi") or 0)),
                         yiv=_avg(row.get("c_yiv"), row.get("p_yiv")),
                         stale=bool(cstale or pstale)))
    if not rows:
        return None, "no usable quotes near the money"

    rows.sort(key=lambda x: x["K"])
    below = [x for x in rows if x["K"] <= F]
    above = [x for x in rows if x["K"] >= F]
    nearest = min(rows, key=lambda x: abs(x["K"] - F))
    if below and above and below[-1]["K"] != above[0]["K"]:
        a, b = below[-1], above[0]
        w = (F - a["K"]) / (b["K"] - a["K"])
        iv = a["iv"] * (1 - w) + b["iv"] * w
        used = [a, b]
    else:
        iv = nearest["iv"]
        used = [nearest]
    # Interpolation only makes sense between neighbouring strikes close to the money.
    if max(abs(x["K"] - F) for x in used) / F > 0.10:
        return None, "no quotes within 10% of the money"

    sigma = nearest["iv"]
    put_delta = bs_delta("put", S, nearest["K"], t, r, q, sigma) if sigma == sigma else math.nan
    spreads = [x["spread"] for x in used if x["spread"] == x["spread"]]
    return AtmQuote(
        expiry=expiry, dte=(expiry - now.astimezone(ET).date()).days, t_years=t, forward=F,
        strike=nearest["K"], iv=iv * 100.0,
        call_iv=nearest["civ"] * 100.0 if nearest["civ"] == nearest["civ"] else math.nan,
        put_iv=nearest["piv"] * 100.0 if nearest["piv"] == nearest["piv"] else math.nan,
        call_mid=nearest["cm"], put_mid=nearest["pm"], put_delta=put_delta,
        rel_spread=max(spreads) if spreads else math.nan,
        open_interest=nearest["oi"], yahoo_iv=nearest["yiv"],
        stale=any(x["stale"] for x in used),
    ), ""


def _avg(a, b) -> float:
    vals = []
    for v in (a, b):
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if v == v and v > 0:
            vals.append(v * 100.0)
    return sum(vals) / len(vals) if vals else math.nan
