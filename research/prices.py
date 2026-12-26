"""25 years of prices for the stocks on the list, downloaded once and kept in cache/research.pkl.

These are today's $50 billion companies. The ones that failed or shrank are missing, so every result is flattered
and only comparisons between stocks on the same dates mean much.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load(path: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    """Closes, volumes, and each company's share count today (market value divided by price)."""
    uni = pd.read_csv(ROOT / "data" / "universe.csv").set_index("yahoo")
    file = Path(path) if path else ROOT / "cache" / "research.pkl"
    if file.exists():
        prices = pd.read_pickle(file)
    else:
        from dashboard.fetch import download_prices
        prices = download_prices(list(uni.index), 25)
        file.parent.mkdir(exist_ok=True)
        pd.to_pickle(prices, file)
    names = [t for t in uni.index if t in prices]
    close = pd.DataFrame({t: prices[t]["Close"] for t in names}).sort_index()
    volume = pd.DataFrame({t: prices[t]["Volume"] for t in names}).reindex(close.index).astype(float)
    return close, volume, uni["market_cap"].reindex(names) / close.iloc[-1]
