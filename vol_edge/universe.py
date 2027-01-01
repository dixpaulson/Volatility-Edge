"""Stock universe: US-listed stocks above a market-cap threshold, from TradingView's screener.

The list is refreshed on every run and cached to data/universe.csv, so a run
still works if TradingView's screener can't be reached.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import requests

SCAN_URL = "https://scanner.tradingview.com/america/scan"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; Volatility-Edge screener)",
    "Content-Type": "application/json",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}


def to_yahoo(ticker: str) -> str:
    """TradingView/exchange ticker -> Yahoo ticker (BRK.B -> BRK-B)."""
    return ticker.replace(".", "-").replace("/", "-")


def fetch_universe(min_market_cap: float, types: list[str], exchanges: list[str],
                   timeout: int = 30, foreign: bool = False) -> pd.DataFrame:
    """Stocks above `min_market_cap`, largest first.

    TradingView calls a listing "primary" only in the company's home market, so the default leaves out TSM, ASML
    and every other ADR. `foreign` keeps them, and second share classes such as GOOG.
    """
    payload = {
        "markets": ["america"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "options": {"lang": "en"},
        "filter": [
            {"left": "market_cap_basic", "operation": "egreater", "right": min_market_cap},
            {"left": "type", "operation": "in_range", "right": types},
            {"left": "exchange", "operation": "in_range", "right": exchanges},
        ] + ([] if foreign else [{"left": "is_primary", "operation": "equal", "right": True}]),
        "columns": ["name", "description", "market_cap_basic", "exchange", "type", "typespecs"],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        "range": [0, 1000],
    }
    resp = requests.post(SCAN_URL, json=payload, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    data = resp.json().get("data", [])
    rows = []
    for item in data:
        name, desc, cap, exch, typ, specs = item["d"]
        if "/" in name or (foreign and "preferred" in (specs or [])):  # preferred shares and other share-class oddities
            continue
        rows.append({"tv_symbol": item["s"], "ticker": name, "yahoo": to_yahoo(name),
                     "name": desc, "market_cap": cap, "exchange": exch, "type": typ})
    df = pd.DataFrame(rows)
    if df.empty:
        raise RuntimeError("TradingView screener returned no stocks")
    return df.drop_duplicates("yahoo").reset_index(drop=True)


def load_universe(cfg: dict, cache_path: Path, log=print, foreign: bool = False) -> tuple[pd.DataFrame, str]:
    """Fresh list from TradingView, falling back to the cached list. Returns (df, source)."""
    try:
        df = fetch_universe(cfg["min_market_cap"], cfg["types"], cfg["exchanges"], foreign=foreign)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(cache_path, index=False)
        return df, "TradingView screener"
    except Exception as exc:  # network or format problem
        if cache_path.exists():
            log(f"! TradingView screener unavailable ({exc}); using cached universe")
            return pd.read_csv(cache_path), "cached list"
        raise RuntimeError(f"Could not load the stock universe: {exc}") from exc
