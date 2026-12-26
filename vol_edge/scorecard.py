"""Logbook of every forecast vs IV, scored against what the stock actually did.

This is the honest test of an edge: once an option's expiry has passed, compare
the volatility the stock really delivered with (a) your forecast and (b) the IV.
If your forecast isn't closer than the IV more often than not, the screen has
no edge, however good the daily lists look.
"""
from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from .volatility import realised_vol_between

LOG_COLUMNS = ["data_date", "ticker", "expiry", "dte", "spot", "iv", "forecast", "forecast_capped",
               "corrected", "edge", "edge_capped", "signal", "robust", "realised", "realised_days", "scored_on"]


def load_logbook(path: Path) -> pd.DataFrame:
    if path.exists():
        df = pd.read_csv(path)
        for c in LOG_COLUMNS:
            if c not in df:
                df[c] = pd.NA
        return df[LOG_COLUMNS]
    return pd.DataFrame(columns=LOG_COLUMNS)


def upsert(log: pd.DataFrame, rows: pd.DataFrame) -> pd.DataFrame:
    """Add today's rows; a re-run on the same data date replaces that date's rows."""
    if rows.empty:
        return log
    rows = rows.reindex(columns=LOG_COLUMNS)
    key_new = set(zip(rows["data_date"].astype(str), rows["ticker"]))
    keep = log[[(str(d), t) not in key_new for d, t in zip(log["data_date"], log["ticker"])]]
    frames = [f for f in (keep, rows) if not f.empty]
    out = pd.concat(frames, ignore_index=True) if frames else rows
    return out.sort_values(["data_date", "ticker"]).reset_index(drop=True)


def score(log: pd.DataFrame, history: dict, asof: pd.Timestamp) -> pd.DataFrame:
    """Fill in realised volatility for entries whose expiry has passed."""
    log = log.copy()
    log["scored_on"] = log["scored_on"].astype("object")
    log["realised"] = pd.to_numeric(log["realised"], errors="coerce")
    log["realised_days"] = pd.to_numeric(log["realised_days"], errors="coerce")
    for i, row in log.iterrows():
        if pd.notna(row["realised"]) and str(row["realised"]) != "":
            continue
        expiry = pd.Timestamp(row["expiry"])
        if expiry > asof:
            continue
        df = history.get(row["ticker"])
        if df is None:
            continue
        vol, n = realised_vol_between(df["Close"], pd.Timestamp(row["data_date"]), expiry)
        if n >= 5 and not math.isnan(vol):
            log.at[i, "realised"] = round(vol, 2)
            log.at[i, "realised_days"] = n
            log.at[i, "scored_on"] = asof.date().isoformat()
    return log


def summarise(log: pd.DataFrame) -> dict:
    s = log.dropna(subset=["realised"]).copy()
    for c in ("realised", "iv", "forecast"):
        s[c] = pd.to_numeric(s[c], errors="coerce")
    s = s.dropna(subset=["realised", "iv", "forecast"])
    out = {"scored": len(s), "logged": len(log)}
    if s.empty:
        return out
    fe, ie = (s["forecast"] - s["realised"]).abs(), (s["iv"] - s["realised"]).abs()
    out["forecast_mae"] = fe.mean()
    out["iv_mae"] = ie.mean()
    out["forecast_closer_pct"] = 100.0 * (fe < ie).mean()
    c = pd.to_numeric(s["corrected"], errors="coerce")
    if c.notna().any():
        ce, k = (c - s["realised"]).abs(), c.notna()
        out["corrected_mae"] = ce[k].mean()
        out["corrected_closer_pct"] = 100.0 * (ce[k] < ie[k]).mean()
    cheap = s[s["signal"] == "cheap"]
    rich = s[s["signal"] == "expensive"]
    if len(cheap):
        out["cheap_n"] = len(cheap)
        out["cheap_hit_pct"] = 100.0 * (cheap["realised"] > cheap["iv"]).mean()
        out["cheap_avg_gap"] = (cheap["realised"] - cheap["iv"]).mean()
    if len(rich):
        out["rich_n"] = len(rich)
        out["rich_hit_pct"] = 100.0 * (rich["realised"] < rich["iv"]).mean()
        out["rich_avg_gap"] = (rich["iv"] - rich["realised"]).mean()
    return out
