"""How far does the volatility forecast run high, and what puts it right?    python -m research.correct_forecast

The screen only picks options that expire before the next earnings report, but the forecast's windows include past
earnings jumps. So this compares the forecast with the volatility that followed in windows without earnings. Yahoo has
no list of old report dates, so an earnings day is taken to be the day in each quarter when a stock's volume stood out
most from its own normal and from the rest of the market. That found 51 of 64 known report days.
"""
from __future__ import annotations

import sys

import numpy as np
import pandas as pd

from research.prices import load

YEAR = np.sqrt(252) * 100
WINDOWS = (10, 20, 60, 250)
WEIGHTS = {"near": (.25, .40, .25, .10), "far": (.10, .25, .40, .25)}  # as in vol_edge.volatility.auto_weights


def forecast(ret: pd.DataFrame, weights) -> pd.DataFrame:
    hv = {w: ret.rolling(w, min_periods=w).std(ddof=1) * YEAR for w in WINDOWS}
    return .75 * sum(a * hv[w] for a, w in zip(weights, WINDOWS)) + .25 * hv[20].rolling(252, min_periods=252).median()


def earnings_days(volume: pd.DataFrame) -> pd.DataFrame:
    rel = volume / volume.rolling(60, min_periods=40).median().shift(1)
    rel = rel.div(rel.median(axis=1), axis=0)
    out = pd.DataFrame(False, index=volume.index, columns=volume.columns)
    for _, g in rel.groupby([rel.index.year, rel.index.quarter]):
        for t in g:
            s = g[t].dropna()
            if len(s) > 40:
                out.loc[s.idxmax(), t] = True
    return out


def samples(close: pd.DataFrame, volume: pd.DataFrame, first_year: int = 2008) -> pd.DataFrame:
    """One row per stock every seventh session, for 15 to 40 sessions ahead."""
    ret = np.log(close / close.shift(1))
    normal = ret.abs().rolling(252, min_periods=252).median() * 1.4826
    capped = ret.clip(lower=-3 * normal, upper=3 * normal).where(normal.notna(), ret)
    f = {k: forecast(ret, w) for k, w in WEIGHTS.items()}
    c = {k: forecast(capped, w) for k, w in WEIGHTS.items()}
    report, rows = earnings_days(volume), []
    pick = np.zeros(len(close), bool)
    pick[::7] = True
    for h in (15, 20, 25, 30, 35, 40):
        after = lambda x: x[::-1].rolling(h, min_periods=h)
        followed = after(ret).std(ddof=1)[::-1].shift(-1) * YEAR
        clear = after(report).max()[::-1].shift(-1) == 0
        k = "near" if h <= 30 else "far"
        ok = clear & f[k].notna() & c[k].notna() & followed.notna() & pick[:, None] & (close.index.year >= first_year)[:, None]
        q = pd.DataFrame({n: x.where(ok).stack().dropna() for n, x in (("forecast", f[k]), ("capped", c[k]), ("followed", followed))}).dropna()
        rows.append(q.assign(h=h, year=q.index.get_level_values(0).year))
    q = pd.concat(rows)
    return q[(q[["forecast", "capped", "followed"]] > .5).all(axis=1)]


def fit(q: pd.DataFrame) -> tuple[float, float]:
    """followed = k * (forecast * capped) ** p, with every horizon counting the same and the average matched."""
    x, y = np.log(q.forecast * q.capped).to_numpy(), np.log(q.followed).to_numpy()
    w = (1 / q.groupby("h").followed.transform("size")).to_numpy()
    p = np.cov(x, y, aweights=w)[0, 1] / np.cov(x, aweights=w)
    return float(np.average(q.followed, weights=w) / np.average(np.exp(p * x), weights=w)), float(p)


def main(path=None) -> None:
    close, volume, _ = load(path)
    q = samples(close, volume)
    k, p = fit(q)
    print(f"{len(q):,} cases, {q.year.min()} to {q.year.max()}\ncorrected = {k:.3f} * (forecast * capped) ** {p:.3f}")
    left_out = pd.Series(np.nan, index=range(len(q)))
    years = q.year.to_numpy()
    for y in np.unique(years):  # judge each year with a formula that never saw it
        k_, p_ = fit(q[years != y])
        left_out[years == y] = (k_ * (q.forecast * q.capped) ** p_).to_numpy()[years == y]
    q = q.assign(corrected=left_out.to_numpy())
    print("\nEach year judged by a formula fitted on the others:")
    for name, m in (("every stock", q.forecast > 0), ("forecast under 35%", q.forecast < 35), ("forecast 35% or more", q.forecast >= 35)):
        g = q[m]
        closer = 100 * ((g.corrected - g.followed).abs() < (g.forecast - g.followed).abs()).mean()
        miss = [(g[c] - g.followed).abs().mean() for c in ("forecast", "corrected")]
        print(f"  {name:22s} forecast {g.forecast.mean():.1f}, corrected {g.corrected.mean():.1f}, followed {g.followed.mean():.1f}; "
              f"average miss {miss[0]:.1f} and {miss[1]:.1f} points; corrected closer {closer:.0f}% of the time")


if __name__ == "__main__":
    main(*sys.argv[1:2])
