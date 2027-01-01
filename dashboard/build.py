"""Build the dashboard's data: python -m dashboard.build --out site/data

Writes stocks.json (one row per stock plus list-wide figures) and px/NN.json (price history and details,
eight stocks per file, loaded when a stock page opens).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import shutil
import sys
import time
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd

from dashboard import fetch, sentiment, trend, value
from vol_edge.session import sessions_between
from vol_edge.volatility import corrected_forecast

ROOT = Path(__file__).resolve().parent.parent
PER_FILE = 8


def log(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def clean(x):
    """JSON-safe copy: numpy to plain numbers, nan and inf to null, long floats shortened."""
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        x = float(x)
        return None if not math.isfinite(x) else float(f"{x:.6g}")
    return x


KNOWN_AS = {"SPCX": "SpaceX", "IBM": "IBM", "SO": "Southern Company", "WMB": "Williams Companies", "AMD": "AMD"}


def display_name(t: str, yahoo: str | None, tv: str) -> str:
    """Short company name. TradingView's wins when Yahoo still shows the name from before a merger."""
    a, b = sentiment.short_name(yahoo or ""), sentiment.short_name(re.sub(r"\s*\((The|New|REIT|Holding Company)\)|\s*Common Stock", "", tv))
    words = lambda x: set(re.findall(r"[a-z0-9]{2,}", x.lower()))
    same = words(a) & words(b) or a.replace(" ", "").lower()[:5] == b.replace(" ", "").lower()[:5]
    return KNOWN_AS.get(t) or (a if a and same else b) or t


def options_readings(folder: Path, today: dt.date, max_days: int = 10) -> dict[str, dict]:
    """Latest usable Volatility Edge row per stock from the daily screens of the last few days."""
    out: dict[str, dict] = {}
    for f in sorted(folder.glob("20??-??-??.csv")):
        try:
            day = dt.date.fromisoformat(f.stem)
        except ValueError:
            continue
        if (today - day).days > max_days:
            continue
        for r in csv.DictReader(f.open()):
            if r.get("status") != "ok":
                continue
            def num(k):
                try:
                    v = float(r[k])
                    return v if math.isfinite(v) else None
                except (KeyError, TypeError, ValueError):
                    return None
            fc, cap, iv, half = num("forecast"), num("forecast_capped"), num("iv"), (num("rel_spread") or 0) / 2
            fcc, buy, sell = num("corrected_iv"), num("iv_buy"), num("iv_sell")
            if fcc is None and fc:  # screens from before 28 December 2026 did not save it
                fcc = corrected_forecast(fc, cap or fc) * math.sqrt(
                    sessions_between(day, dt.date.fromisoformat(r["expiry"])) / 252 / (num("dte") / 365))
            out[r["ticker"]] = {"fcc": fcc, "buy": buy or iv * (1 + half), "sell": sell or iv * (1 - half),
                                "oi": num("open_interest"), "spread": num("rel_spread"), "hv10": num("hv_short"),
                                "fcap": cap, "live": bool(r.get("quoted_at")), "iv": num("iv"), "fc": num("forecast"), "edge": num("edge"), "edgec": num("edge_capped"),
                                "sig": r.get("signal"), "robust": r.get("robust") == "True", "exp": r.get("expiry"),
                                "dte": num("dte"), "ivp": num("iv_pctile"), "date": day.isoformat()}
    return out


def left_the_list(members: Path, tickers: list[str], today: dt.date, days: int = 400) -> list[str]:
    """Stocks that were on the list in the last `days` days but are not now. Their prices keep the Shortlist's
    record honest: leaving out companies that shrank or were bought would flatter it."""
    if not members.exists():
        return []
    now, oldest = set(tickers), (today - dt.timedelta(days)).isoformat()
    return [r["t"] for r in csv.DictReader(members.open()) if r["t"] not in now and r["latest"] >= oldest]


def on_calendar(close: pd.Series, cal: pd.DatetimeIndex) -> dict:
    """Closes as the site stores them: s = position of the first one on the calendar, c = the closes from there."""
    s = close.reindex(cal)
    k = cal.get_loc(s.first_valid_index())
    return {"s": int(k), "c": [float(f"{x:.5g}") if x < 1e4 else round(x) for x in s.iloc[k:].ffill()]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data")
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--limit", type=int, default=0, help="only the N largest stocks")
    ap.add_argument("--offline", action="store_true", help="use saved answers only (prices are still downloaded)")
    ap.add_argument("--reddit", default="", help="use this JSON file for the Reddit counts instead of downloading them")
    a = ap.parse_args(argv)
    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    opt = {"years": 25, "chart_years": 15, "recent_sessions": 20, "reddit": True} | cfg.get("dashboard", {})
    out, store = Path(a.out), fetch.Store(Path(a.cache))
    today = fetch.today_et()

    uni_csv = ROOT / "data" / "universe.csv"
    if a.offline:
        uni, source = pd.read_csv(uni_csv), "saved list"
    else:
        from vol_edge.universe import load_universe
        uni, source = load_universe(cfg["universe"], uni_csv, log)
    if a.limit:
        uni = uni.head(a.limit)
    tickers = list(uni["yahoo"])
    log(f"{len(tickers)} stocks from the {source}")

    # ---- downloads
    prices = fetch.download_prices(tickers + ["SPY", "^TNX", "^VIX"], int(opt["years"]), log)
    fetch.NAMES.update(dict(zip(uni["yahoo"], uni["name"])))
    stale: dict[str, list[str]] = {}
    if not a.offline:
        if fetch.wait_for_quotes(log):
            stale["quote"] = fetch.refresh(store, "quote", tickers, 12, log=log)
        else:
            stale["quote"] = tickers

        def statement_age(t: str) -> float:  # daily for a week after earnings, otherwise every five days
            hist = ((store.data("quote", t) or {}).get("earningsHistory") or {}).get("history") or []
            q = value.raw(hist[-1].get("quarter")) if hist else None
            fresh = q and (time.time() - q) / 86400 < 75 and store.age_hours("statements", t) > 24
            return 20 if fresh else 24 * 5
        stale["statements"] = fetch.refresh(store, "statements", tickers, statement_age, log=log)
        stale["news"] = fetch.refresh(store, "news", tickers, 6, log=log)
    reddit = {}
    if a.reddit:
        reddit = json.loads(Path(a.reddit).read_text())
    elif opt["reddit"] and not a.offline:
        reddit = fetch.fetch_reddit(log=log)
    quotes = {t: store.data("quote", t) for t in tickers}
    fx = fetch.fx_to_usd({((q or {}).get("financialData") or {}).get("financialCurrency") for q in quotes.values()}
                         | {"USD"}, log)

    # ---- one row per stock
    headlines = fetch.pool_news(store, tickers)
    rf = float(prices["^TNX"]["Close"].iloc[-1]) / 100 if "^TNX" in prices else .043
    edge = options_readings(ROOT / "data" / "screens", today)
    rows, detail, closes = {}, {}, {}
    last_day = max(prices[t].index[-1] for t in tickers if t in prices)
    for r in uni.itertuples():
        t = r.yahoo
        if t not in prices or not quotes.get(t):
            log(f"! {t} left out: no {'prices' if t not in prices else 'quote'}")
            continue
        df = prices[t]
        price = float(df["Close"].iloc[-1])
        q, st = quotes[t], store.data("statements", t) or {}
        name = (q.get("price") or {}).get("longName") or r.name
        short = display_name(t, name, r.name)
        row = {"t": t, "tv": r.tv_symbol, "n": short, "full": name if short.split()[0] in name else r.name}
        row |= trend.reading(df, int(opt["recent_sessions"]))
        f = value.fundamentals(q, st, price, df["Close"], fx, today)
        raw_news = headlines[t]
        news = sentiment.news_reading(t, name, raw_news)
        an, sh = sentiment.analyst_reading(q, price, sentiment.calls_from_headlines(t, name, raw_news)), sentiment.short_reading(q)
        det = {"path": f.pop("path", None), "actual_to": f.pop("actual_to", None), "spike": f.pop("spike", None),
               "years": f.pop("years", None), "sur": f.pop("surprises", None), "news": news.pop("items"),
               "calls": an.pop("recent")}
        row |= f
        row["news"], row["an"], row["short"] = news, an, sh
        row["sent"] = sentiment.blend(news, an, sh)
        row["reddit"] = fetch.reddit_for(reddit, t)
        row["vol"] = edge.get(t)
        rows[t], detail[t], closes[t] = row, det, df["Close"]
    trend.add_strength(rows)

    # ---- list-wide figures
    cal = prices["SPY"].index[prices["SPY"].index >= last_day - pd.DateOffset(years=int(opt["chart_years"]))]
    vix = float(prices["^VIX"]["Close"].iloc[-1]) if "^VIX" in prices else None
    meta = {"asof": last_day.date().isoformat(), "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
            "rf": rf, "vix": vix, "universe": len(rows), "source": source, "recent": int(opt["recent_sessions"]),
            "reddit": bool(reddit), "stale": {k: v for k, v in stale.items() if v},
            "cal": [int(d.toordinal()) for d in cal.date], "per_file": PER_FILE,
            "breadth": trend.breadth(closes), "weekly": trend.weekly_crosses(closes), "evidence": trend.evidence(closes)}
    if out.exists():
        shutil.rmtree(out)
    (out / "px").mkdir(parents=True)
    order = list(rows)
    for i, t in enumerate(order):
        rows[t]["f"] = i // PER_FILE
    (out / "stocks.json").write_text(json.dumps(clean({"meta": meta, "rows": list(rows.values())}), separators=(",", ":")))
    for i in range(0, len(order), PER_FILE):
        part = {}
        for t in order[i:i + PER_FILE]:
            part[t] = {**on_calendar(closes[t], cal), **detail[t]}
        (out / "px" / f"{i // PER_FILE:02d}.json").write_text(json.dumps(clean(part), separators=(",", ":")))
    spreads = ROOT / "data" / "spreads" / "latest.json"  # the page prefers a newer copy from the repository
    if spreads.exists():
        shutil.copy(spreads, out / "spreads.json")
    gone = left_the_list(ROOT / "data" / "members.csv", tickers, today)
    old = fetch.download_prices(gone, 2, log, tries=1) if gone else {}
    extra = {t: on_calendar(df["Close"], cal) for t, df in old.items() if df["Close"].reindex(cal).notna().any()}
    store.root.mkdir(parents=True, exist_ok=True)
    (store.root / "extra_px.json").write_text(json.dumps(clean(extra), separators=(",", ":")))
    size = sum(p.stat().st_size for p in out.rglob("*.json")) / 1e6
    log(f"wrote {len(rows)} stocks, {size:.1f} MB, prices to {meta['asof']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
