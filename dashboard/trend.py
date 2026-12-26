"""EMA 50/200 crosses, 2,500-day lines, momentum, and what past signals led to."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

FAST, SLOW = 50, 200
WINDOW, MIN_WINDOW = 2500, 1000
LINES = (-3, -2, -1, 0, 1, 2, 3)


def ema(x: np.ndarray, n: int) -> np.ndarray:
    """Matches TradingView's ta.ema: blank for n - 1 bars, starts at their simple average, alpha = 2 / (n + 1)."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        tail = np.concatenate([[np.mean(x[:n])], x[n:]])
        out[n - 1:] = pd.Series(tail).ewm(span=n, adjust=False).mean().to_numpy()
    return out


def sessions_to_cross(fast: float, slow: float, price: float) -> float | None:
    """Sessions until the two EMAs meet if every close from here equals `price`. None if they never would.

    With a flat price each EMA closes a fixed share of its distance to the price per day, so the crossing
    point has a closed form. They only meet when the price is beyond the slow line, seen from the fast one.
    """
    a, b = fast - price, slow - price
    if a == 0 or b == 0 or a * b <= 0 or abs(a) <= abs(b):
        return None
    qf, qs = 1 - 2 / (FAST + 1), 1 - 2 / (SLOW + 1)
    return math.log(a / b) / math.log(qs / qf)


def crosses(close: np.ndarray) -> list[tuple[int, int]]:
    """(bar index, +1 golden / -1 death) for every EMA 50/200 cross, ignoring the first 200 bars."""
    if len(close) < SLOW:
        return []
    d = ema(close, FAST) - ema(close, SLOW)
    up = d > 0
    idx = np.nonzero(up[1:] != up[:-1])[0] + 1
    return [(int(i), 1 if up[i] else -1) for i in idx if i >= SLOW]


# ------------------------------------------------------------------ 2,500-day lines
def rolling_channel(close: np.ndarray, window: int = WINDOW, min_window: int = MIN_WINDOW) -> dict:
    """Log-price regression channel ending at every bar. Each bar only uses data up to that bar.

    Returns arrays (nan before min_window): z = distance from the middle line in standard deviations of
    the residuals, mid = log middle line at that bar, sd = residual standard deviation, slope per bar, r2.
    """
    y = np.log(close)
    n = len(y)
    i = np.arange(n, dtype=float)
    c0, cy = np.arange(1, n + 1, dtype=float), np.cumsum(y)
    cxy, cyy = np.cumsum(i * y), np.cumsum(y * y)
    end = np.arange(n)
    L = np.minimum(end + 1, window)
    start = end - L  # index before the window, -1 when the window starts at 0

    def win(c):
        return c[end] - np.where(start >= 0, c[np.maximum(start, 0)], 0.0)

    m = L.astype(float)
    sy, sxy_abs, syy = win(cy), win(cxy), win(cyy)
    x0 = (start + 1).astype(float)
    sxy = sxy_abs - x0 * sy  # x measured from the window's first bar
    sx, sxx = m * (m - 1) / 2, (m - 1) * m * (2 * m - 1) / 6
    with np.errstate(divide="ignore", invalid="ignore"):
        den = m * sxx - sx * sx
        slope = (m * sxy - sx * sy) / den
        icpt = (sy - slope * sx) / m
        sst = syy - sy * sy / m
        ssr = np.maximum(sst - slope * slope * den / m, 0)
        sd = np.sqrt(ssr / m)
        mid = icpt + slope * (m - 1)
        z = (y - mid) / sd
        r2 = 1 - ssr / sst
    bad = L < min_window
    for a in (z, mid, sd, slope, r2):
        a[bad] = np.nan
    return {"z": z, "mid": mid, "sd": sd, "slope": slope, "r2": r2, "len": L}


def rolling_flat(close: np.ndarray, window: int = WINDOW, min_window: int = MIN_WINDOW) -> dict:
    """Plain moving average and population standard deviation, like Bollinger Bands with length 2,500."""
    n = len(close)
    cs, cs2 = np.cumsum(close), np.cumsum(close * close)
    end = np.arange(n)
    L = np.minimum(end + 1, window)
    start = end - L
    s = cs - np.where(start >= 0, cs[np.maximum(start, 0)], 0.0)
    s2 = cs2 - np.where(start >= 0, cs2[np.maximum(start, 0)], 0.0)
    mean = s / L
    sd = np.sqrt(np.maximum(s2 / L - mean * mean, 0))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (close - mean) / sd
    bad = L < min_window
    for a in (z, mean, sd):
        a[bad] = np.nan
    return {"z": z, "mid": mean, "sd": sd, "len": L}


def line_reading(z: np.ndarray, line_price, price: float, recent: int = 20, near: float = 0.25) -> dict | None:
    """Where a stock sits between the sigma lines, what it crossed lately and which line it is closing in on."""
    if len(z) < 30 or not np.isfinite(z[-1]):
        return None
    now = float(z[-1])
    out = {"z": round(now, 2), "z5": _r(z[-6]), "z21": _r(z[-22])}
    # latest crossing in the last `recent` sessions
    w = z[-(recent + 1):]
    cross = None
    for j in range(len(w) - 1, 0, -1):
        a, b = w[j - 1], w[j]
        if not (np.isfinite(a) and np.isfinite(b)):
            break
        hit = [k for k in LINES if (a - k) * (b - k) < 0 or (b == k and a != k)]
        if hit:
            k = hit[-1] if b > a else hit[0]
            cross = {"k": k, "dir": 1 if b > a else -1, "ago": len(w) - 1 - j}
            break
    out["cross"] = cross
    # the line it is heading for, judged on the last five sessions
    drift = now - float(z[-6]) if np.isfinite(z[-6]) else 0.0
    above = [k for k in LINES if k > now]
    below = [k for k in LINES if k <= now]
    target = (above[0] if above else None) if drift > 0 else (below[-1] if below else None)
    if target is not None:
        out["next"] = {"k": target, "dist": round(abs(now - target), 2), "pct": round(line_price(target) / price - 1, 4)}
        out["closing"] = bool(abs(now - target) <= near)
    else:
        out["next"], out["closing"] = None, False
    return out


def _r(x, nd: int = 2):
    return round(float(x), nd) if x is not None and np.isfinite(x) else None


# ------------------------------------------------------------------ one stock
def rsi(close: np.ndarray, n: int = 14) -> float | None:
    if len(close) < n * 3:
        return None
    d = pd.Series(np.diff(close))
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
    return 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)


def reading(df: pd.DataFrame, recent: int = 20) -> dict:
    """Everything price-based for one stock. df has High, Low, Close, Volume on its trading days."""
    c = df["Close"].to_numpy(float)
    n, p = len(c), float(c[-1])
    r = {"bars": n, "price": p, "date": df.index[-1].date().isoformat()}

    def ret(k):
        return round(p / c[-1 - k] - 1, 4) if n > k else None

    r.update(d1=ret(1), w1=ret(5), m1=ret(21), m3=ret(63), m6=ret(126), y1=ret(252), y3=ret(756))
    year = df.index[-1].year
    prev = df["Close"][df.index.year < year]
    r["ytd"] = round(p / float(prev.iloc[-1]) - 1, 4) if len(prev) else None
    hi, lo = float(df["High"].iloc[-252:].max()), float(df["Low"].iloc[-252:].min())
    r.update(hi52=hi, lo52=lo, off_hi=round(p / hi - 1, 4), rsi=_r(rsi(c), 1))
    v = df["Volume"].to_numpy(float)
    base = np.nanmean(v[-51:-1]) if n > 51 else np.nan
    r["rvol"] = _r(v[-1] / base) if base and np.isfinite(base) and base > 0 else None
    ret20 = np.diff(np.log(c[-21:])) if n > 21 else np.array([])
    r["hv20"] = _r(ret20.std(ddof=1) * math.sqrt(252) * 100, 1) if len(ret20) else None

    e50, e200 = ema(c, FAST), ema(c, SLOW)
    if n >= FAST:
        r["e50"] = float(e50[-1])
        r["vs50"] = round(p / e50[-1] - 1, 4)
    if n >= SLOW:
        gap = e50 / e200 - 1
        r.update(e200=float(e200[-1]), vs200=round(p / e200[-1] - 1, 4), gap=round(float(gap[-1]), 5),
                 gap5=round(float(gap[-6]), 5) if n > SLOW + 6 else None, up=bool(gap[-1] > 0))
        ev = crosses(c)
        if ev:
            i, d = ev[-1]
            r["cross"] = {"dir": d, "ago": n - 1 - i, "date": df.index[i].date().isoformat(), "since": round(p / c[i] - 1, 4)}
        eta = sessions_to_cross(float(e50[-1]), float(e200[-1]), p)
        r["eta"] = round(eta, 1) if eta is not None else None

    ch, fl = rolling_channel(c), rolling_flat(c)
    if np.isfinite(ch["z"][-1]):
        mid, sd = ch["mid"][-1], ch["sd"][-1]
        rd = line_reading(ch["z"], lambda k: math.exp(mid + k * sd), p, recent)
        rd.update(mid=float(math.exp(mid)), sd=round(float(sd), 5), slope=float(ch["slope"][-1]), len=int(ch["len"][-1]),
                  growth=round(math.exp(ch["slope"][-1] * 252) - 1, 4), r2=_r(ch["r2"][-1]))
        r["chan"] = rd
        rf = line_reading(fl["z"], lambda k: fl["mid"][-1] + k * fl["sd"][-1], p, recent)
        rf.update(mid=float(fl["mid"][-1]), sd=float(fl["sd"][-1]), len=int(fl["len"][-1]))
        r["flat"] = rf
    return r


# ------------------------------------------------------------------ the whole list
def add_strength(rows: dict[str, dict]) -> None:
    """Relative strength 1-99: rank of recent performance within the list, last quarter counted double."""
    raw = {}
    for t, r in rows.items():
        parts = [(2, r.get("m3")), (1, r.get("m6")), (1, r.get("y1"))]
        parts = [(w, x) for w, x in parts if x is not None]
        if len(parts) >= 2:
            raw[t] = sum(w * x for w, x in parts) / sum(w for w, _ in parts)
    order = sorted(raw, key=raw.get)
    for i, t in enumerate(order):
        rows[t]["rs"] = max(1, min(99, round(100 * (i + 0.5) / len(order))))


def breadth(closes: dict[str, pd.Series], weeks: int = 260) -> list[tuple[str, int, int]]:
    """(date, stocks with the 50 above the 200, stocks counted) for each week, plus the latest day."""
    up = {}
    for t, s in closes.items():
        if len(s) > SLOW:
            c = s.to_numpy(float)
            up[t] = pd.Series(ema(c, FAST) > ema(c, SLOW), index=s.index).iloc[SLOW:]
    f = pd.DataFrame(up).sort_index()
    f = f[f.index.dayofweek < 5]
    counted, on = f.notna().sum(axis=1), (f == True).sum(axis=1)  # noqa: E712  (NaN-safe)
    out = pd.DataFrame({"on": on, "n": counted})
    out = out[out["n"] > 0.5 * out["n"].max()]
    wk = out.groupby(out.index.to_period("W")).tail(1).iloc[-weeks:]
    return [(d.date().isoformat(), int(r.on), int(r.n)) for d, r in wk.iterrows()]


def weekly_crosses(closes: dict[str, pd.Series], weeks: int = 104) -> list[tuple[str, int, int]]:
    """(last trading day of the week, golden crosses, death crosses)."""
    days = sorted(set().union(*(s.index[-weeks * 6:] for s in closes.values())))
    ends = pd.Series(days, index=pd.DatetimeIndex(days)).groupby(pd.DatetimeIndex(days).to_period("W")).max().iloc[-weeks:]
    count = {w: [0, 0] for w in ends.index}
    for s in closes.values():
        for i, d in crosses(s.to_numpy(float)):
            w = s.index[i].to_period("W")
            if w in count:
                count[w][0 if d > 0 else 1] += 1
    return [(ends[w].date().isoformat(), *count[w]) for w in ends.index]


def evidence(closes: dict[str, pd.Series]) -> dict:
    """What followed past signals in these same stocks, next to what followed an ordinary day.

    The list is today's giants, so every number is flattered by survivorship: only the gap between a
    signal and an ordinary day means anything, and deep dips are flattered most, because the companies
    that never recovered are not on the list.
    """
    H = (20, 60, 120)
    ev = {1: {h: [] for h in H}, -1: {h: [] for h in H}}
    base = {h: [] for h in H}
    zone = {m: {"fwd": {}, "stocks": {}, "spells": {}, "any": []} for m in ("chan", "flat")}
    first = None
    for t, s in closes.items():
        c = s.to_numpy(float)
        n = len(c)
        if n < SLOW + 60:
            continue
        first = s.index[SLOW] if first is None else min(first, s.index[SLOW])
        for h in H:
            if n > SLOW + h:
                base[h].append((c[SLOW + h:] / c[SLOW:-h] - 1)[::5])
        for i, d in crosses(c):
            for h in H:
                if i + h < n:
                    ev[d][h].append(c[i + h] / c[i] - 1)
        if n >= WINDOW + 252:
            idx = np.arange(WINDOW, n - 252, 5)
            fwd = c[idx + 252] / c[idx] - 1
            for m, fn in (("chan", rolling_channel), ("flat", rolling_flat)):
                zz = fn(c, min_window=WINDOW)["z"][idx]
                b = np.clip(np.floor(zz), -3, 2).astype(int)
                zone[m]["any"].append(fwd)
                for k in np.unique(b):
                    at = idx[b == k]
                    k = int(k)
                    zone[m]["fwd"].setdefault(k, []).append(fwd[b == k])
                    zone[m]["stocks"].setdefault(k, set()).add(t)
                    zone[m]["spells"][k] = zone[m]["spells"].get(k, 0) + 1 + int((np.diff(at) > 60).sum())

    def stat(x):
        x = np.asarray(x, float)
        return {"n": int(len(x)), "med": round(float(np.median(x)), 4), "win": round(float((x > 0).mean()), 3)} if len(x) else None

    out = {"from": first.date().isoformat() if first is not None else None,
           "golden": {h: stat(ev[1][h]) for h in H}, "death": {h: stat(ev[-1][h]) for h in H},
           "any": {h: stat(np.concatenate(base[h])) if base[h] else None for h in H}}
    for m, z in zone.items():
        if z["any"]:
            out[m] = {"any": stat(np.concatenate(z["any"])),
                      "zones": [{"lo": k, "stocks": len(z["stocks"][k]), "spells": z["spells"][k], **stat(np.concatenate(v))}
                                for k, v in sorted(z["fwd"].items())]}
    return out
