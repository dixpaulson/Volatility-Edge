"""Which simple swing rules beat the average stock on the list?    python -m research.swing_rules

Each signal is bought at the next close and compared with the average of all listed stocks over the same days. A stock
only counts while it was already worth $20 billion (today's share count times that day's price).
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from dashboard.trend import ema
from research.prices import load


def tvalue(x: pd.Series, lags: int) -> float:
    """t-value of a monthly average that allows for holding periods that overlap (Newey-West)."""
    x = x.dropna().to_numpy()
    e = x - x.mean()
    v = e @ e / len(x) + sum(2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / len(x) for k in range(1, lags + 1))
    return x.mean() / np.sqrt(v / len(x))


def main(path=None) -> None:
    close, _, shares = load(path)
    close = close[close.index >= "2001-06-01"]

    def line(n):
        return pd.DataFrame({t: pd.Series(ema(c.to_numpy(float), n), index=c.index) for t in close if len(c := close[t].dropna()) >= n}).reindex(index=close.index, columns=close.columns)
    fast, slow = line(50), line(200)
    change = lambda n: close / close.shift(n) - 1
    strength = ((2 * change(63) + change(126) + change(252)) / 4).rank(axis=1, pct=True) * 100
    up, ok = fast > slow, slow.notna() & change(252).notna() & (close.mul(shares, axis=1) >= 20e9)
    golden = up & ~up.shift(1, fill_value=False) & slow.shift(1).notna() & ok
    monthly = pd.DataFrame(False, index=close.index, columns=close.columns)
    monthly.iloc[::21] = True
    trend = monthly & ok & up & (close > slow)
    rules = {"golden cross": golden, "uptrend, strength under 50": trend & (strength < 50), "uptrend, strength 50 to 80": trend & (strength >= 50) & (strength < 80),
             "uptrend, strength 80 to 90": trend & (strength >= 80) & (strength < 90), "uptrend, strength 90 or more": trend & (strength >= 90)}
    for h, lags in ((20, 1), (60, 4), (120, 8)):
        later = close.shift(-1 - h) / close.shift(-1) - 1
        lead = later.sub(later.where(ok).mean(axis=1), axis=0)
        print(f"\nNext {h} sessions, points ahead of the average stock on the list")
        for name, signal in rules.items():
            x = lead.where(signal).stack().dropna()
            d = x.index.get_level_values(0)
            by_month = x.groupby(d.year * 12 + d.month).mean()
            print(f"  {name:30s} {len(x):6,} cases  average {100 * x.mean():+.1f}  typical {100 * x.median():+.1f}  ahead {100 * (x > 0).mean():.0f}%  t {tvalue(by_month, lags):+.1f}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
