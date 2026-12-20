"""Price history, rates and option chains from Yahoo Finance (via yfinance)."""
from __future__ import annotations

import datetime as dt
import math
import random
import time

import pandas as pd
import yfinance as yf

RATE_SYMBOL = "^IRX"  # 13-week US Treasury bill yield, in percent


def with_retry(fn, tries: int = 4, base_sleep: float = 2.0):
    last = None
    for attempt in range(1, tries + 1):
        try:
            return fn()
        except Exception as exc:  # yfinance raises many types, including rate limits
            last = exc
            if attempt < tries:
                time.sleep(base_sleep * attempt + random.uniform(0, 1.0))
    raise last


def download_history(tickers: list[str], period: str = "2y", chunk: int = 80) -> dict:
    """Daily bars for many tickers. Returns {ticker: DataFrame[Close, Dividends]}."""
    out: dict[str, pd.DataFrame] = {}
    for i in range(0, len(tickers), chunk):
        batch = tickers[i:i + chunk]
        df = with_retry(lambda: yf.download(
            batch, period=period, interval="1d", auto_adjust=False, actions=True,
            group_by="ticker", threads=True, progress=False))
        for t in batch:
            try:
                sub = df[t] if isinstance(df.columns, pd.MultiIndex) else df
            except KeyError:
                continue
            if "Close" not in sub:
                continue
            sub = sub[["Close"] + (["Dividends"] if "Dividends" in sub else [])].copy()
            sub = sub.dropna(subset=["Close"])
            if not sub.empty:
                sub.index = pd.to_datetime(sub.index).tz_localize(None)
                out[t] = sub
        time.sleep(1.0)
    return out


def risk_free_rate(history: dict, fallback: float) -> float:
    df = history.get(RATE_SYMBOL)
    if df is None or df.empty:
        return fallback
    v = float(df["Close"].dropna().iloc[-1])
    return v / 100.0 if 0 < v < 25 else fallback


def dividend_yield(df: pd.DataFrame, spot: float, asof: pd.Timestamp) -> float:
    if "Dividends" not in df or spot <= 0:
        return 0.0
    d = df["Dividends"].fillna(0)
    last_year = d[(d.index > asof - pd.Timedelta(days=365)) & (d.index <= asof)]
    return float(last_year.sum()) / spot


def option_expiries(ticker: yf.Ticker) -> list[dt.date]:
    return [dt.date.fromisoformat(x) for x in with_retry(lambda: ticker.options)]


def next_earnings(ticker: yf.Ticker, today: dt.date) -> dt.date | None:
    """Next earnings date from Yahoo's calendar, or None if unknown."""
    try:
        cal = with_retry(lambda: ticker.calendar, tries=2)
    except Exception:
        return None
    dates = []
    if isinstance(cal, dict):
        raw = cal.get("Earnings Date") or []
        dates = raw if isinstance(raw, (list, tuple)) else [raw]
    elif isinstance(cal, pd.DataFrame) and "Earnings Date" in cal.index:
        dates = list(cal.loc["Earnings Date"].values)
    parsed = []
    for d in dates:
        try:
            parsed.append(pd.Timestamp(d).date())
        except Exception:
            continue
    future = [d for d in parsed if d >= today]
    return min(future) if future else None


def option_chain(ticker: yf.Ticker, expiry: dt.date):
    chain = with_retry(lambda: ticker.option_chain(expiry.isoformat()))
    return chain.calls, chain.puts


def is_number(x) -> bool:
    try:
        return not math.isnan(float(x))
    except (TypeError, ValueError):
        return False
