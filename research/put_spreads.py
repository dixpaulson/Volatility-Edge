"""Do put credit spreads do better when the price is near its 200-week average?    python -m research.put_spreads

Every week since 2006, one 28-day spread on each stock that passed step 1 that day: worth $30 billion (today's share
count times that day's price), implied volatility of 30% to 55%, and a rising 200-week average. The short strike gives
a 75% chance of profit and the exits are the checklist's: out at twice the credit, or as soon as the stock closes below
the short strike; a stop that follows the price down; out with 75% earned at two weeks left, or 90% at one week.

Old option prices are not available, so they are modelled. Implied volatility is a formula fitted to the real quotes of
231 stocks on 31 December 2026 (it explains 90% of the differences between them), and puts below the price get the same
extra volatility as on that day. Selling and closing each cost 5% of the credit. The list holds today's large companies,
so the ones that failed are missing and every result is flattered. Compare the rows with each other, not with zero.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from research.swing_rules import tvalue
from vol_edge.spreads import AT, NEAR, SLOPE_WEEKS, WEEKS

ROOT = Path(__file__).resolve().parent.parent
DAYS, COST, SMILE = 28, .05, .10


def ncdf(x):
    """Normal distribution for arrays (Abramowitz and Stegun 26.2.17, good to seven decimals)."""
    k = 1 / (1 + .2316419 * np.abs(x))
    tail = np.exp(-x * x / 2) / np.sqrt(2 * np.pi) * k * (.319381530 + k * (-.356563782 + k * (1.781477937 + k * (-1.821255978 + k * 1.330274429))))
    return np.where(x > 0, 1 - tail, tail)


def put(S, K, t, iv):
    sd = iv * np.sqrt(np.maximum(t, 1e-9))
    d = (np.log(S / K) + sd * sd / 2) / sd
    return K * ncdf(sd - d) - S * ncdf(-d)


def smile(S, K, t, iv):
    return iv * np.clip(1 + SMILE * np.log(S / K) / (iv * np.sqrt(np.maximum(t, 1 / 365))), .85, 1.8)


def value(S, K1, K2, t, iv):
    return put(S, K1, t, smile(S, K1, t, iv)) - put(S, K2, t, smile(S, K2, t, iv))


def sell(S, iv, chance=.75, width=.2):
    """Short strike, long strike and credit for a 75% chance of profit. The width is a fifth of the expected move."""
    t = DAYS / 365
    W, lo, hi = width * iv * np.sqrt(t) * S, S * np.exp(-3 * iv * np.sqrt(t)), S.copy()
    for _ in range(40):
        K = (lo + hi) / 2
        credit = value(S, K, K - W, t, iv)
        sd = smile(S, K - credit, t, iv) * np.sqrt(t)
        p = ncdf((np.log(S / (K - credit)) - sd * sd / 2) / sd)
        lo, hi = np.where(p > chance, K, lo), np.where(p > chance, hi, K)
    return K, K - W, credit


def one(close: pd.Series, cap_now: float) -> pd.DataFrame | None:
    """Every weekly trade on one stock. `result` is in credits: +1 keeps the whole credit, -1 loses as much again."""
    c, n = close.to_numpy(float), len(close)
    if n < 1100:
        return None
    day = close.index.values.astype("datetime64[D]").astype(int)
    ret = np.log(close).diff()
    hv = lambda d: ret.rolling(d).std() * np.sqrt(252) * 100
    iv = (np.exp(.879) * hv(21) ** .093 * hv(126) ** .283 * hv(250) ** .381 / 100).to_numpy()
    week = pd.Series(close.index.to_period("W-FRI"))
    last = (week != week.shift(-1)).to_numpy()
    avg = pd.Series(np.nan, index=range(n))
    weeks = pd.Series(c[last], index=np.where(last)[0])
    mean = weeks.rolling(WEEKS).mean()
    avg.loc[mean.index], rising = mean, pd.Series(False, index=range(n))
    rising.loc[mean.index] = (mean > mean.shift(SLOPE_WEEKS)).to_numpy()
    low = close.shift(21).rolling(231).min().to_numpy()
    raised = (pd.Series(iv).rolling(252).rank(pct=True) >= .7).to_numpy()
    i = np.where(last & rising.to_numpy() & (np.arange(n) < n - 22) & (iv >= .30) & (iv <= .55) & (c * cap_now / c[-1] >= 30e9))[0]
    if not len(i):
        return None
    S, t0 = c[i], DAYS / 365
    K1, K2, credit = sell(S, iv[i])
    expiry = day[i] + DAYS
    end = np.searchsorted(day, expiry, side="right") - 1
    result, stop, held = np.full(len(i), np.nan), 2 * credit, np.ones(len(i), bool)
    for k in range(1, DAYS):
        q = np.minimum(i + k, n - 1)
        now, left = c[q], np.maximum(expiry - day[q], 0) / 365
        done = i + k == end
        cost = np.where(done, np.maximum(K1 - now, 0) - np.maximum(K2 - now, 0), value(now, K1, K2, left, iv[q]))
        out = held & (done | (cost >= stop) | (now < K1) | ((left <= t0 / 2) & (cost <= credit / 4)) | ((left <= t0 / 4) & (cost <= credit / 10)))
        result[out] = (1 - cost / credit - COST * np.where(done, 1, 2))[out]
        held &= ~out
        for reached, new in ((.5, 1), (.25, .5), (.125, .25)):
            stop = np.where(cost <= reached * credit, np.minimum(stop, new * credit), stop)
        if not held.any():
            break
    return pd.DataFrame({"day": close.index[i], "result": result, "dist": S / avg.to_numpy()[i] - 1, "up": S > c[i - 5], "raised": raised[i], "low": S / low[i] - 1})


def main(path=None) -> None:
    uni = pd.read_csv(ROOT / "data" / "spreads" / "universe.csv").drop_duplicates("market_cap").set_index("yahoo")
    file = Path(path) if path else ROOT / "cache" / "research30.pkl"
    if file.exists():
        prices = pd.read_pickle(file)
    else:
        from dashboard.fetch import download_prices
        prices = download_prices(list(uni.index), 25)
        file.parent.mkdir(exist_ok=True)
        pd.to_pickle(prices, file)
    with np.errstate(invalid="ignore", divide="ignore"):
        x = pd.concat([d for t in uni.index if t in prices and (d := one(prices[t]["Close"].dropna(), uni["market_cap"][t])) is not None]).dropna(subset=["result"])
    month = x["day"].dt.to_period("M")
    usual = x.groupby(month)["result"].mean()
    near = x["dist"].between(*AT)
    rows = {"any week (step 1 only)": x["dist"] > -9, "near support": near, "  and up on the week": near & x["up"], "  and IV raised": near & x["raised"],
            "  all three": near & x["up"] & x["raised"], "  near support, still falling": near & ~x["up"], "getting close": (x["dist"] > AT[1]) & (x["dist"] <= NEAR),
            "further above": x["dist"] > NEAR, "below support": x["dist"] < AT[0], "within 5% of an old one-year low": x["low"].between(0, .05)}
    print(f"{len(x):,} trades since {x['day'].min():%B %Y}. Results per $100 of credit.")
    for name, q in rows.items():
        y, m = x[q], month[q]
        lead = (y.groupby(m)["result"].mean() - usual).dropna()
        won = y["result"] > 0
        t = f"t {tvalue(lead, 2):+.1f}" if name[0] != "a" else ""
        print(f"  {name:34s}{len(y):7,} trades  won {won.mean():.0%}  average {100 * y['result'].mean():+5.1f}  wins {100 * y['result'][won].mean():+.0f}, "
              f"losses {100 * y['result'][~won].mean():+.0f}  worst {100 * y['result'].min():+.0f}  against the same month {100 * lead.mean():+.1f} {t}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
