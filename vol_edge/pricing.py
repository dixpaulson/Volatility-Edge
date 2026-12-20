"""Black-Scholes pricing with a continuous dividend yield, and an implied-volatility solver.

IV is solved from each option's bid/ask mid rather than trusting Yahoo's own
`impliedVolatility` field, which is often stale or computed from last trades.
"""
from __future__ import annotations

import math

_SQRT2 = math.sqrt(2.0)


def ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / _SQRT2))


def _d1_d2(S, K, t, r, q, sigma):
    st = sigma * math.sqrt(t)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * t) / st
    return d1, d1 - st


def bs_price(kind: str, S: float, K: float, t: float, r: float, q: float, sigma: float) -> float:
    """European option price. kind = 'call' or 'put'."""
    if t <= 0 or sigma <= 0:
        fwd_intrinsic = S * math.exp(-q * max(t, 0)) - K * math.exp(-r * max(t, 0))
        return max(fwd_intrinsic, 0.0) if kind == "call" else max(-fwd_intrinsic, 0.0)
    d1, d2 = _d1_d2(S, K, t, r, q, sigma)
    if kind == "call":
        return S * math.exp(-q * t) * ncdf(d1) - K * math.exp(-r * t) * ncdf(d2)
    return K * math.exp(-r * t) * ncdf(-d2) - S * math.exp(-q * t) * ncdf(-d1)


def bs_delta(kind: str, S: float, K: float, t: float, r: float, q: float, sigma: float) -> float:
    d1, _ = _d1_d2(S, K, t, r, q, sigma)
    if kind == "call":
        return math.exp(-q * t) * ncdf(d1)
    return math.exp(-q * t) * (ncdf(d1) - 1.0)


def implied_vol(kind: str, price: float, S: float, K: float, t: float, r: float, q: float,
                lo: float = 1e-4, hi: float = 5.0, tol: float = 1e-7, max_iter: int = 200) -> float:
    """Volatility (decimal) that makes the model price equal `price`. NaN if impossible."""
    if not (price > 0 and S > 0 and K > 0 and t > 0):
        return math.nan
    disc_s, disc_k = S * math.exp(-q * t), K * math.exp(-r * t)
    if kind == "call":
        lower, upper = max(disc_s - disc_k, 0.0), disc_s
    else:
        lower, upper = max(disc_k - disc_s, 0.0), disc_k
    if price <= lower + 1e-10 or price >= upper:
        return math.nan
    f_lo = bs_price(kind, S, K, t, r, q, lo) - price
    f_hi = bs_price(kind, S, K, t, r, q, hi) - price
    if f_lo > 0 or f_hi < 0:
        return math.nan
    for _ in range(max_iter):
        mid = 0.5 * (lo + hi)
        f_mid = bs_price(kind, S, K, t, r, q, mid) - price
        if abs(f_mid) < tol or (hi - lo) < 1e-8:
            return mid
        if f_mid > 0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)
