"""Downloads for the dashboard, with a per-stock cache.

Every answer is cached in cache/<kind>/<ticker>.json with the time it was
fetched. If Yahoo refuses a request, the last good answer is used and the stock
is listed as stale, so one bad request never blanks a stock.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import random
import re
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf
from yfinance.data import YfData

from dashboard import sentiment

warnings.filterwarnings("ignore")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

QUOTE_URL = "https://query2.finance.yahoo.com/v10/finance/quoteSummary/"
SEARCH_URL = "https://query2.finance.yahoo.com/v1/finance/search"
REDDIT_URL = "https://apewisdom.io/api/v1.0/filter/all-stocks/page/{page}"

QUOTE_MODULES = ["price", "assetProfile", "summaryDetail", "defaultKeyStatistics", "financialData",
                 "earningsTrend", "earningsHistory", "calendarEvents", "recommendationTrend",
                 "upgradeDowngradeHistory", "netSharePurchaseActivity"]

INCOME = ["DilutedEPS", "NormalizedIncome", "NetIncomeCommonStockholders", "TotalRevenue", "GrossProfit",
          "OperatingIncome", "EBIT", "EBITDA", "InterestExpense", "PretaxIncome", "TaxProvision",
          "DilutedAverageShares"]
CASH = ["FreeCashFlow", "OperatingCashFlow", "CapitalExpenditure", "StockBasedCompensation",
        "RepurchaseOfCapitalStock", "CashDividendsPaid"]
BALANCE = ["TotalDebt", "NetDebt", "CashCashEquivalentsAndShortTermInvestments", "CommonStockEquity",
           "TotalAssets", "CurrentAssets", "CurrentLiabilities", "InvestedCapital", "OrdinarySharesNumber"]


class Store:
    """Tiny JSON cache: one file per kind and ticker."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def path(self, kind: str, ticker: str) -> Path:
        return self.root / kind / f"{ticker}.json"

    def read(self, kind: str, ticker: str):
        p = self.path(kind, ticker)
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text())
        except ValueError:
            return None

    def write(self, kind: str, ticker: str, data) -> None:
        p = self.path(kind, ticker)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"at": time.time(), "data": data}))

    def data(self, kind: str, ticker: str):
        rec = self.read(kind, ticker)
        return rec["data"] if rec else None

    def age_hours(self, kind: str, ticker: str) -> float:
        rec = self.read(kind, ticker)
        return (time.time() - rec["at"]) / 3600 if rec else float("inf")


def _get(url: str, params: dict, tries: int = 4) -> dict:
    """GET through yfinance's session (it carries Yahoo's cookie and crumb), backing off when refused."""
    wait, last = 4.0, None
    for attempt in range(tries):
        try:
            r = YfData().get(url=url, params=params, timeout=25)
            if r.status_code == 200:
                return r.json()
            last = f"HTTP {r.status_code}"
        except Exception as exc:  # network errors and yfinance's own rate-limit error
            last = f"{type(exc).__name__}: {str(exc)[:80]}"
        if attempt < tries - 1:
            time.sleep(wait + random.uniform(0, 2))
            wait *= 2
    raise RuntimeError(last)


def wait_for_quotes(log=print, minutes: float = 12) -> bool:
    """Yahoo sometimes refuses the token its quote pages need. Wait for it instead of failing 250 times."""
    end = time.time() + minutes * 60
    while True:
        try:
            _get(QUOTE_URL + "KO", {"modules": "price", "formatted": "false", "symbol": "KO"}, tries=1)
            return True
        except RuntimeError as exc:
            if time.time() > end:
                log(f"! Yahoo quote pages unavailable ({exc}); using the last saved answers")
                return False
            data = YfData()
            data._crumb = data._cookie = None
            time.sleep(45)


def fetch_quote(t: str) -> dict:
    j = _get(QUOTE_URL + t, {"modules": ",".join(QUOTE_MODULES), "formatted": "false", "symbol": t})
    res = (j.get("quoteSummary") or {}).get("result") or []
    if not res:
        raise RuntimeError("empty answer")
    out = res[0]
    prof = out.get("assetProfile") or {}
    out["assetProfile"] = {k: prof.get(k) for k in ("sector", "industry", "country", "website", "longBusinessSummary")}
    hist = (out.get("upgradeDowngradeHistory") or {}).get("history") or []
    cutoff = time.time() - 190 * 86400
    out["upgradeDowngradeHistory"] = [h for h in hist if h.get("epochGradeDate", 0) >= cutoff]
    return out


NAMES: dict[str, str] = {}  # ticker -> company name, set by the build so thin news searches can be repeated by name


def _search_news(q: str) -> list[dict]:
    j = _get(SEARCH_URL, {"q": q, "quotesCount": 1, "newsCount": 25, "enableFuzzyQuery": "false"})
    keep = ("title", "publisher", "link", "providerPublishTime", "relatedTickers")
    return [{k: n.get(k) for k in keep} for n in j.get("news", [])]


def fetch_news(t: str) -> list[dict]:
    """Headlines for a ticker. If few of them name the company, search again by its name."""
    items = _search_news(t)
    name = NAMES.get(t, t)
    pat, fresh = sentiment.matcher(t, name), time.time() - 21 * 86400
    hits = sum((n.get("providerPublishTime") or 0) > fresh and sentiment.is_about(t, pat, n.get("title") or "") for n in items)
    if hits < 8:
        have = {n.get("link") for n in items}
        items += [n for n in _search_news(sentiment.names_for(t, name)[0]) if n.get("link") not in have]
    return items


def _frame(df: pd.DataFrame | None, rows: list[str]) -> dict:
    if df is None or df.empty:
        return {}
    out = {}
    for row in rows:
        if row in df.index:
            vals = {c.date().isoformat(): float(v) for c, v in df.loc[row].items() if pd.notna(v)}
            if vals:
                out[row] = dict(sorted(vals.items()))
    return out


def fetch_statements(t: str) -> dict:
    tk = yf.Ticker(t)
    out = {"income_y": _frame(tk.get_income_stmt(freq="yearly"), INCOME),
           "income_q": _frame(tk.get_income_stmt(freq="quarterly"), INCOME),
           "income_t": _frame(tk.get_income_stmt(freq="trailing"), INCOME),
           "cash_y": _frame(tk.get_cash_flow(freq="yearly"), CASH),
           "cash_t": _frame(tk.get_cash_flow(freq="trailing"), CASH),
           "bal_q": _frame(tk.get_balance_sheet(freq="quarterly"), BALANCE),
           "bal_y": _frame(tk.get_balance_sheet(freq="yearly"), BALANCE)}
    if not any(out.values()):
        raise RuntimeError("no statements")
    return out


def pool_news(store: Store, tickers: list[str]) -> dict[str, list[dict]]:
    """Each stock's headlines plus those Yahoo returned for another stock but tagged with this one."""
    own = {t: list(store.data("news", t) or []) for t in tickers}
    tagged: dict[str, list[dict]] = {}
    for items in own.values():
        for n in items:
            for k in n.get("relatedTickers") or []:
                tagged.setdefault({"BRK-B": "BRK-A", "GOOG": "GOOGL"}.get(k, k), []).append(n)
    out = {}
    for t in tickers:
        seen, merged = set(), []
        for n in own[t] + tagged.get(t, []):
            key = n.get("link") or n.get("title")
            if key not in seen:
                seen.add(key)
                merged.append(n)
        out[t] = merged
    return out


FETCHERS = {"quote": fetch_quote, "news": fetch_news, "statements": fetch_statements}


def refresh(store: Store, kind: str, tickers: list[str], max_age_hours, workers: int = 3,
            pause: float = 0.25, log=print) -> list[str]:
    """Bring one kind of data up to date for every ticker. Returns the tickers still on an old answer."""
    age = max_age_hours if callable(max_age_hours) else (lambda t: max_age_hours)
    todo = [t for t in tickers if store.age_hours(kind, t) > age(t)]
    failed: list[str] = []

    def one(t: str) -> None:
        try:
            data = FETCHERS[kind](t)
            if kind == "news":  # searches only return the latest few, so keep building up the last 60 days
                have, cutoff = {n.get("link") for n in data}, time.time() - sentiment.CALL_DAYS * 86400
                data += [n for n in store.data(kind, t) or [] if n.get("link") not in have and (n.get("providerPublishTime") or 0) > cutoff]
            store.write(kind, t, data)
        except Exception as exc:
            failed.append(t)
            log(f"  {kind} {t}: {type(exc).__name__} {str(exc)[:100]}")
        time.sleep(pause)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, todo))
    log(f"{kind}: fetched {len(todo) - len(failed)}, reused {len(tickers) - len(todo)}, failed {len(failed)}")
    return failed


def download_prices(tickers: list[str], years: int, log=print, tries: int = 3) -> dict[str, pd.DataFrame]:
    """Daily bars, split-adjusted but not dividend-adjusted, like TradingView's default chart."""
    out: dict[str, pd.DataFrame] = {}
    todo = list(dict.fromkeys(tickers))
    for attempt in range(tries):
        for i in range(0, len(todo), 40):
            batch = todo[i:i + 40]
            try:
                df = yf.download(batch, period=f"{years}y", interval="1d", auto_adjust=False, actions=False,
                                 group_by="ticker", threads=4, progress=False)
            except Exception as exc:
                log(f"  prices batch {i}: {type(exc).__name__} {str(exc)[:100]}")
                continue
            for t in batch:
                try:
                    sub = df[t][["High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
                except KeyError:
                    continue
                if not sub.empty:
                    sub.index = pd.to_datetime(sub.index).tz_localize(None)
                    out[t] = sub
            time.sleep(1.2)
        todo = [t for t in tickers if t not in out]
        if not todo or attempt == tries - 1:
            break
        time.sleep(20 * (attempt + 1))
    log(f"prices: {len(out)} of {len(set(tickers))}" + (f", missing {todo}" if todo else ""))
    return out


def fetch_reddit(pages: int = 8, log=print) -> dict:
    """Mentions on Reddit's stock forums over the last 24 hours, from ApeWisdom's public counts."""
    out: dict[str, dict] = {}
    for page in range(1, pages + 1):
        try:
            r = requests.get(REDDIT_URL.format(page=page), timeout=20,
                             headers={"User-Agent": "Volatility-Edge dashboard (personal project)"})
            r.raise_for_status()
            j = r.json()
        except Exception as exc:
            log(f"! Reddit counts page {page}: {type(exc).__name__} {str(exc)[:80]}")
            break
        for x in j.get("results", []):
            key = re.sub(r"[./]", "-", str(x.get("ticker", ""))).upper()
            if key:
                out[key] = {"rank": x.get("rank"), "mentions": x.get("mentions"), "upvotes": x.get("upvotes"),
                            "mentions_prev": x.get("mentions_24h_ago"), "rank_prev": x.get("rank_24h_ago")}
        if page >= int(j.get("pages") or 0):
            break
        time.sleep(1)
    log(f"Reddit: {len(out)} tickers")
    return out


SAME_COMPANY = {"GOOGL": ["GOOG"], "BRK-A": ["BRK-B", "BRK"]}


def reddit_for(counts: dict, t: str) -> dict | None:
    """Counts for one stock, adding its other share class. Left out where the ticker is an everyday word (ALL, NOW)."""
    if t in sentiment.WORDY - {"META", "LITE", "COHR", "BNY", "CAH", "HUM", "CTAS", "AME"}:
        return None
    hits = [counts[k] for k in [t, *SAME_COMPANY.get(t, [])] if k in counts]
    if not hits:
        return None
    return {"n": sum(h.get("mentions") or 0 for h in hits), "prev": sum(h.get("mentions_prev") or 0 for h in hits),
            "up": sum(h.get("upvotes") or 0 for h in hits), "rank": min(h.get("rank") or 9999 for h in hits)}


def fx_to_usd(currencies: set[str], log=print) -> dict[str, float]:
    """US dollars per unit of each reporting currency."""
    rates = {"USD": 1.0}
    need = sorted(c for c in currencies if c and c != "USD")
    if need:
        got = download_prices([f"{c}USD=X" for c in need], years=1, log=lambda *_: None)
        for c in need:
            df = got.get(f"{c}USD=X")
            if df is not None and not df.empty:
                rates[c] = float(df["Close"].iloc[-1])
            else:
                log(f"! no exchange rate for {c}")
    return rates


def today_et() -> dt.date:
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("America/New_York")).date()
