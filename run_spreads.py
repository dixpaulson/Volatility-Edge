"""Find put credit spreads for the site's Put spreads page. Writes data/spreads/latest.json.

    python run_spreads.py            # with the daily screen, while option quotes are live
    python run_spreads.py --force    # outside market hours, with the last session's closing quotes
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from dashboard.build import clean
from dashboard.sentiment import short_name
from vol_edge import market_data as md
from vol_edge import occ
from vol_edge import spreads as ps
from vol_edge.options import ET, atm_quote, years_to_expiry
from vol_edge.screen import split_today
from vol_edge.session import close_time, is_open, trading_years
from vol_edge.universe import load_universe
from vol_edge.volatility import corrected_forecast, forecast_volatility

ROOT = Path(__file__).resolve().parent
FOLDER = ROOT / "data" / "spreads"


class Refused(Exception):
    """Yahoo is not answering. Better to keep the last list than to publish half of one."""


def log(msg: str) -> None:
    print(msg, flush=True)


class Yahoo:
    """Asks Yahoo, retries, and stops everything once it has refused many times in a row."""

    def __init__(self, ticker=None, give_up_after: int = 12, pause: float = 2.0):
        self.ticker, self.limit, self.pause = ticker or md.yf.Ticker, give_up_after, pause
        self.in_a_row, self.lock = 0, threading.Lock()

    def ask(self, question):
        if self.in_a_row >= self.limit:
            raise Refused("Yahoo stopped answering")
        try:
            answer = md.with_retry(question, tries=3, base_sleep=self.pause)
        except Exception:
            with self.lock:
                self.in_a_row += 1
            raise
        with self.lock:
            self.in_a_row = 0
        return answer

    def expiries(self, tk) -> list[dt.date]:
        def question():
            if not (found := tk.options):  # only stocks with busy options are asked about, so none means a refusal
                raise RuntimeError("no expiries")
            return [dt.date.fromisoformat(x) for x in found]
        return self.ask(question)

    def chain(self, tk, expiry: dt.date):
        def question():
            c = tk.option_chain(expiry.isoformat())
            if c.calls is None or c.puts is None or c.puts.empty:
                raise RuntimeError("empty option chain")
            return c.calls, c.puts
        return self.ask(question)


def volatility(close: pd.Series, iv: float, now: dt.datetime, expiry: dt.date, t: float, cfg: dict) -> dict:
    """The Volatility Edge reading beside the IV: the corrected forecast, and where the IV sits in the past year."""
    f = cfg["forecast"]
    args = (close, (expiry - now.date()).days, tuple(f["windows"]), f["trading_days"], f["normal_lookback"], f["pull_toward_normal"])
    base, capped = forecast_volatility(*args), forecast_volatility(*args, cap_k=f["jump_cap"])
    if base is None:
        return {"fc": None, "ivp": None, "iv_up": False}
    fc = corrected_forecast(base.forecast, capped.forecast if capped else base.forecast) * math.sqrt(trading_years(now, expiry) / t)
    ivp = base.iv_percentile(iv)
    return {"fc": fc, "ivp": ivp, "iv_up": ivp >= ps.IV_HIGH}


def read_stock(ticker: str, chart: dict, hist: pd.DataFrame, yahoo: Yahoo, now: dt.datetime, r: float, cfg: dict, live: bool) -> dict:
    """IV, earnings date and the best spreads for one stock. `why` says what stands in the way of a trade."""
    sp, S, today = cfg["spreads"], chart["price"], now.date()
    closes, _, asof = split_today(hist, now)
    q = md.dividend_yield(hist, S, asof)
    limits = sp if live else sp | {"min_fill": -9.0}  # quotes left over from the close are wide, but their middle is still a guide
    tk = yahoo.ticker(ticker)
    expiries, earnings = yahoo.expiries(tk), md.next_earnings(tk, today)
    fit = ps.pick_expiries(expiries, today, earnings, sp)[:2]  # the second is for when the first is too thinly quoted
    blocked = not fit                                          # reports too soon: read the IV, offer no spread
    row, why = None, "no expiry about a month away"
    for expiry in fit or ps.pick_expiries(expiries, today, None, sp)[:1]:
        try:
            calls, puts = yahoo.chain(tk, expiry)
        except RuntimeError as exc:  # a weekly expiry that has just been listed can be empty
            why = str(exc)
            continue
        t = years_to_expiry(expiry, now)
        quote, why = atm_quote(calls, puts, S, expiry, now, r, q, allow_last_price=not live)
        if quote is None:
            continue
        found, why = ([], "earnings") if blocked else ps.find_spreads(ps.read_puts(puts, S, t, r, q), S, t, r, q, quote.iv / 100, limits)
        if row and not found:
            break
        vol = volatility(closes, quote.iv, now, expiry, t, cfg)
        if blocked:
            vol["iv_up"] = False  # the earnings report is in this IV, so it says nothing about a jump
        for x in found:
            x["stop"] = [ps.stop_price(x, S, t - d / 365, r, q) for d in (7, 14)]
            del x["ivs"], x["ivl"]
        row = {"iv": quote.iv, "exp": expiry.isoformat(), "dte": quote.dte, "earn": earnings.isoformat() if earnings else None,
               "sp": found, "why": why} | vol
        if found or blocked:
            break
    if row is None:
        raise ValueError(why)
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="run outside market hours, with the last session's closing quotes")
    ap.add_argument("--out", default=str(FOLDER / "latest.json"))
    args = ap.parse_args(argv)
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    sp, now = cfg["spreads"], dt.datetime.now(ET)
    if not is_open(now) and not args.force:
        log("The market is closed, so option quotes are not live. Use --force to run with the closing quotes.")
        return 0

    # ---- step 1, the parts that need no option quotes
    stocks, source = load_universe(sp, FOLDER / "universe.csv", log, foreign=True)
    traded, month = occ.option_volume(now.date(), FOLDER / "option_volume.csv", log)
    volume = {t: float(traded.get(occ.occ_symbol(t), 0)) for t in stocks["yahoo"]}
    stocks = ps.one_per_company(stocks, volume)
    busy = [t for t in stocks["yahoo"] if volume[t] >= min(sp["option_volume"])]
    log(f"{len(stocks)} companies from {source}, {len(busy)} with busy options in {month}")
    history = md.download_history(busy + [md.RATE_SYMBOL], period="10y")
    r = md.risk_free_rate(history, cfg["options"]["risk_free_fallback"])
    charts = {t: c for t in busy if t in history and (c := ps.chart_reading(history[t]["Close"]))}
    if len(charts) < 0.5 * len(busy):
        raise Refused(f"prices for only {len(charts)} of {len(busy)} stocks")
    rising = [t for t in busy if t in charts and charts[t]["rising"]]
    last_bar = pd.Series([history[t].index[-1] for t in rising]).mode()[0].date()
    live = is_open(now) and last_bar == now.date()
    if not live:
        if not args.force:
            log("No trading session today (holiday). Nothing to do.")
            return 0
        now = dt.datetime.combine(last_bar, close_time(last_bar), ET) - dt.timedelta(minutes=1)
    log(f"{len(rising)} have a rising {ps.WEEKS}-week average. Reading their options as of {now:%Y-%m-%d %H:%M} ET")

    # ---- the option chains, with a second try for stocks Yahoo fumbled
    yahoo, rows, failed = Yahoo(), {}, {}

    def sweep(tickers: list[str]) -> None:
        with ThreadPoolExecutor(cfg["data"]["workers"]) as pool:
            jobs = {t: pool.submit(read_stock, t, charts[t], history[t], yahoo, now, r, cfg, live) for t in tickers}
        for t, job in jobs.items():
            failed.pop(t, None)
            try:
                rows[t] = {"t": t} | charts[t] | job.result()
            except ValueError as exc:  # Yahoo answered, and there is nothing to trade
                log(f"  {t}: {exc}")
            except Exception as exc:
                failed[t] = str(exc)[:60] or type(exc).__name__
    sweep(rising)
    if failed:
        log(f"  second try for {len(failed)}: " + " ".join(list(failed)[:20]))
        time.sleep(20)
        yahoo.in_a_row = 0
        sweep(list(failed))
    if len(failed) > 0.25 * len(rising):
        raise Refused(f"no option chains for {len(failed)} of {len(rising)} stocks")
    if failed:
        log(f"! not read: {failed}")

    # ---- step 1's IV test, step 2's order, and the file for the site
    info = stocks.set_index("yahoo")
    cal = max((c["weekly"].index for c in charts.values()), key=len)
    lo, hi = sp["iv"]
    fits = sorted((x for x in rows.values() if lo <= x["iv"] <= hi), key=ps.rank_key)
    for x in fits:
        s = info.loc[x["t"]]
        x |= {"tv": s["tv_symbol"], "n": short_name(s["name"]) or x["t"], "cap": s["market_cap"], "ov": volume[x["t"]], "stage": ps.stage(x["dist"]), "wk": ps.on_weeks(x.pop("weekly"), cal)}
        del x["rising"]
    meta = {"at": now.isoformat(timespec="minutes"), "live": live, "month": month, "rate": r, "weeks": ps.WEEKS, "at_support": ps.AT, "near": ps.NEAR,
            "stocks": len(stocks), "rising": len(rising), "missing": {t: volume[t] for t in failed}, "cal": [d.toordinal() for d in cal.date], **{k: sp[k] for k in ("min_market_cap", "option_volume", "iv", "pop", "max_loss", "shown")}}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(clean({"meta": meta, "rows": fits}), separators=(",", ":")))
    for v in sp["option_volume"]:
        some = [x for x in fits if x["ov"] >= v]
        log(f"{len(some)} at {v:,}+ contracts a day: " + " ".join(f"{x['t']}{x['dist']:+.0%}" for x in some[:8]))
    log(f"wrote {out} ({out.stat().st_size / 1e3:.0f} kB)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Refused as exc:
        log(f"! {exc}. The last list stays in place.")
        sys.exit(1)
