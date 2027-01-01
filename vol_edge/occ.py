"""Option contracts traded per stock, from the Options Clearing Corporation's monthly file.

OCC clears every US-listed option and offers these reports for scripts:
https://www.theocc.com/market-data/market-data-reports/other-market-data-info/batch-processing
"""
from __future__ import annotations

import datetime as dt
from collections import Counter
from pathlib import Path

import pandas as pd
import requests

from .market_data import with_retry
from .session import is_trading_day

URL = "https://marketdata.theocc.com/onn-volume-download"


def occ_symbol(yahoo: str) -> str:
    """OCC writes share classes without punctuation: BRK-B -> BRKB."""
    return yahoo.replace("-", "").replace(".", "")


def parse_volume(text: str) -> dict[str, int]:
    """Contracts per stock from the fixed-width file.

    Each line holds the stock (6 characters), the option symbol (6), the exchange (1), then the quantities traded for
    customers, firms and market makers (9 each). A contract is counted for its buyer and its seller, so the sum is
    halved. Lines whose option symbol is not the stock's own are FLEX or adjusted contracts, and are left out.
    """
    total: Counter = Counter()
    for line in text.splitlines():
        stock, option, numbers = line[:6].strip(), line[6:12].strip(), line[13:40]
        if stock and stock == option and len(numbers) == 27 and numbers.isdigit():
            total[stock] += int(numbers[:9]) + int(numbers[9:18]) + int(numbers[18:])
    return {k: v // 2 for k, v in total.items()}


def last_full_month(today: dt.date, back: int = 0) -> tuple[dt.date, int]:
    """The last trading day of the month before `today` (or `back` months earlier), and that month's trading days."""
    end = today.replace(day=1) - dt.timedelta(1)
    for _ in range(back):
        end = end.replace(day=1) - dt.timedelta(1)
    days = [d for d in (end.replace(day=i) for i in range(1, end.day + 1)) if is_trading_day(d)]
    return days[-1], len(days)


def fetch_volume(day: dt.date) -> dict[str, int]:
    def get() -> str:
        r = requests.get(URL, timeout=120, headers={"User-Agent": "Volatility-Edge (personal research)"}, params={
            "productKind": "options", "reportType": "M", "reportDate": f"{day:%Y%m%d}", "reportFormat": "volume",
            "issues": "all", "reportView": "raw"})
        r.raise_for_status()
        return r.text
    return parse_volume(with_retry(get, tries=3))


def option_volume(today: dt.date, saved: Path, log=print) -> tuple[pd.Series, str]:
    """Average contracts a day for each stock over the last full month, and that month as YYYY-MM.

    The month is saved, so OCC is asked once a month. If a new month is not out yet, the saved one stays in use.
    """
    day, sessions = last_full_month(today)
    old = pd.read_csv(saved) if saved.exists() else None
    if old is not None and old["month"].iloc[0] == f"{day:%Y-%m}":
        return old.set_index("occ")["per_day"], f"{day:%Y-%m}"
    for back in (0, 1):
        day, sessions = last_full_month(today, back)
        try:
            total = fetch_volume(day)
        except Exception as exc:
            log(f"! OCC volume for {day:%Y-%m}: {type(exc).__name__} {str(exc)[:80]}")
            continue
        if len(total) > 2000:  # a month that is not finished comes back empty
            new = pd.DataFrame({"occ": list(total), "per_day": [round(v / sessions) for v in total.values()], "month": f"{day:%Y-%m}"})
            new = new[new["per_day"] >= 100].sort_values("occ")
            saved.parent.mkdir(parents=True, exist_ok=True)
            new.to_csv(saved, index=False)
            return new.set_index("occ")["per_day"], f"{day:%Y-%m}"
        log(f"! OCC has no volume for {day:%Y-%m} yet")
    if old is None:
        raise RuntimeError("no option volumes from OCC and none saved")
    return old.set_index("occ")["per_day"], str(old["month"].iloc[0])
