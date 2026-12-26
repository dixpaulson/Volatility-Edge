"""The daily screen: forecast vs at-the-money IV for every stock in the universe."""
from __future__ import annotations

import datetime as dt
import math
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pandas as pd

from . import market_data as md
from .options import ET, atm_quote, choose_expiry, rank_expiries
from .session import trading_years
from .volatility import corrected_forecast, forecast_volatility


def split_today(df: pd.DataFrame, now: dt.datetime) -> tuple[pd.Series, float, pd.Timestamp]:
    """Return (closes for the volatility maths, current price, data date).

    During the session Yahoo's last daily bar is today's partial bar: use it as the
    current price but leave it out of the completed-day volatility windows.
    """
    close = df["Close"].dropna()
    last_date = close.index[-1].date()
    today = now.astimezone(ET).date()
    session_open = now.astimezone(ET).time() < dt.time(16, 0)
    if last_date == today and session_open and len(close) > 1:
        return close.iloc[:-1], float(close.iloc[-1]), pd.Timestamp(today)
    return close, float(close.iloc[-1]), pd.Timestamp(last_date)


def screen_one(yahoo: str, df: pd.DataFrame, now: dt.datetime, r: float, cfg: dict,
               allow_last_price: bool, ticker_factory=None) -> dict:
    fc_cfg, op_cfg, sig = cfg["forecast"], cfg["options"], cfg["signal"]
    row = {"ticker": yahoo, "status": "skip", "reason": ""}
    try:
        hv_close, spot, data_date = split_today(df, now)
        row.update(spot=spot, data_date=data_date.date().isoformat())
        q = md.dividend_yield(df, spot, data_date)

        tk = (ticker_factory or md.yf.Ticker)(yahoo)
        expiries = md.option_expiries(tk)
        if not expiries:
            row["reason"] = "no listed options"
            return row
        today = now.astimezone(ET).date()
        earnings = md.next_earnings(tk, today)
        row["next_earnings"] = earnings.isoformat() if earnings else ""
        ranked, why = rank_expiries(expiries, today, earnings, op_cfg["target_dte"],
                                    op_cfg["min_dte"], op_cfg["max_dte"])
        if not ranked:
            row["reason"] = why
            return row
        quote = None
        for expiry in ranked[:3]:  # best expiry first; fall back if its quotes are too thin
            calls, puts = md.option_chain(tk, expiry)
            cand, why = atm_quote(calls, puts, spot, expiry, now, r, q, allow_last_price)
            if cand is None:
                continue
            if (not allow_last_price and cand.rel_spread == cand.rel_spread
                    and cand.rel_spread > op_cfg["max_rel_spread"]):
                why = "bid-ask too wide"
                continue
            if not cand.open_interest >= op_cfg["min_open_interest"]:
                why = "open interest too low"
                continue
            quote = cand
            break
        if quote is None:
            row["reason"] = why
            return row

        windows = tuple(fc_cfg["windows"])
        base = forecast_volatility(hv_close, quote.dte, windows, fc_cfg["trading_days"],
                                   fc_cfg["normal_lookback"], fc_cfg["pull_toward_normal"])
        capped = forecast_volatility(hv_close, quote.dte, windows, fc_cfg["trading_days"],
                                     fc_cfg["normal_lookback"], fc_cfg["pull_toward_normal"],
                                     cap_k=fc_cfg["jump_cap"])
        if base is None:
            row["reason"] = "not enough price history"
            return row

        edge = base.forecast - quote.iv
        edge_c = capped.forecast - quote.iv if capped else math.nan
        min_edge = sig["min_edge"]
        signal = "cheap" if edge >= min_edge else "expensive" if edge <= -min_edge else "none"
        robust = bool((signal == "cheap" and edge_c >= min_edge) or
                      (signal == "expensive" and edge_c <= -min_edge))
        corrected = corrected_forecast(base.forecast, capped.forecast if capped else base.forecast)
        # quoted volatility counts calendar days, so count the trading days this option really has left
        corrected_iv = corrected * math.sqrt(trading_years(now, quote.expiry) / quote.t_years)
        half = quote.rel_spread / 2 if quote.rel_spread == quote.rel_spread else 0.0
        put_mid = quote.put_mid if quote.put_mid == quote.put_mid else math.nan
        capital = (put_mid * 100 + abs(quote.put_delta) * 100 * spot
                   if put_mid == put_mid and quote.put_delta == quote.put_delta else math.nan)
        row.update(
            status="ok", reason="", expiry=quote.expiry.isoformat(), dte=quote.dte,
            strike=quote.strike, iv=round(quote.iv, 2), call_iv=round(quote.call_iv, 2),
            put_iv=round(quote.put_iv, 2), yahoo_iv=round(quote.yahoo_iv, 2),
            forecast=round(base.forecast, 2), forecast_capped=round(capped.forecast, 2) if capped else math.nan,
            corrected=round(corrected, 2), corrected_iv=round(corrected_iv, 2),
            edge_corrected=round(corrected_iv - quote.iv, 2),
            iv_buy=round(quote.iv * (1 + half), 2), iv_sell=round(quote.iv * (1 - half), 2),
            quoted_at="" if allow_last_price else now.astimezone(ET).isoformat(timespec="minutes"),
            edge=round(edge, 2), edge_capped=round(edge_c, 2), signal=signal, robust=robust,
            hv_short=round(base.hv[windows[0]], 2), hv_medium=round(base.hv[windows[1]], 2),
            hv_long=round(base.hv[windows[2]], 2), hv_year=round(base.hv[windows[3]], 2),
            normal_low=round(base.normal_low, 2), normal_median=round(base.normal_median, 2),
            normal_high=round(base.normal_high, 2), iv_pctile=round(base.iv_percentile(quote.iv), 1),
            weights="/".join(f"{w:g}" for w in base.weights), dividend_yield=round(q * 100, 2),
            put_mid=round(put_mid, 2) if put_mid == put_mid else math.nan,
            put_delta=round(quote.put_delta, 3), rel_spread=round(quote.rel_spread, 4),
            open_interest=quote.open_interest, capital=round(capital, 0) if capital == capital else math.nan,
            stale=quote.stale,
        )
        return row
    except Exception as exc:
        row["reason"] = f"error: {type(exc).__name__}"
        row["error"] = str(exc)[:200]
        return row


def run_screen(universe: pd.DataFrame, history: dict, now: dt.datetime, r: float, cfg: dict,
               allow_last_price: bool = False, workers: int = 4, log=print, ticker_factory=None) -> pd.DataFrame:
    rows = []
    todo = [t for t in universe["yahoo"] if t in history]
    missing = [t for t in universe["yahoo"] if t not in history]
    rows += [{"ticker": t, "status": "skip", "reason": "no price history"} for t in missing]
    started = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(screen_one, t, history[t], now, r, cfg, allow_last_price, ticker_factory): t
                for t in todo}
        for i, fut in enumerate(as_completed(futs), 1):
            rows.append(fut.result())
            if i % 25 == 0:
                log(f"  {i}/{len(todo)} screened ({time.time() - started:.0f}s)")
    res = pd.DataFrame(rows)
    names = universe.set_index("yahoo")["name"].to_dict()
    res.insert(1, "name", res["ticker"].map(names))
    return res
