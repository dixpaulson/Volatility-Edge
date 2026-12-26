"""Realised-volatility forecast.

This mirrors the "Vol Edge Dashboard" TradingView indicator so the screener and
the chart always agree:

* realised volatility over four windows (default 10, 20, 60, 250 days),
  sample standard deviation of daily log returns, annualised with sqrt(252);
* a "normal range" = 25th / 50th / 75th percentile (nearest-rank) of the
  medium-window volatility over the last year;
* weights chosen from the option's days to expiry (short options lean on recent
  windows, long options on the long ones);
* a pull toward the normal (median) level, because volatility mean-reverts;
* optional capping of jump days at N x a robust "normal day".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

ROBUST_SD_FACTOR = 1.4826  # median(|x|) * 1.4826 ~= standard deviation for normal data


def pine_round(x: float) -> int:
    """Round half up, like Pine's math.round (Python's round() rounds half to even)."""
    return int(math.floor(x + 0.5))


def log_returns(close: pd.Series) -> pd.Series:
    close = close.dropna()
    close = close[close > 0]
    return np.log(close / close.shift(1)).dropna()


def cap_returns(ret: pd.Series, k: float, lookback: int) -> pd.Series:
    """Clip each day's return to +/- k x a robust estimate of a normal day's size."""
    robust = ret.abs().rolling(lookback, min_periods=lookback).median() * ROBUST_SD_FACTOR
    capped = ret.clip(lower=-k * robust, upper=k * robust)
    return capped.where(robust.notna(), ret)


def hv_series(ret: pd.Series, window: int, trading_days: float) -> pd.Series:
    """Rolling annualised realised volatility in percent."""
    return ret.rolling(window, min_periods=window).std(ddof=1) * math.sqrt(trading_days) * 100.0


def nearest_rank(values, pct: float) -> float:
    """Nearest-rank percentile (same method as Pine's ta.percentile_nearest_rank)."""
    v = sorted(x for x in values if x is not None and not math.isnan(x))
    if not v:
        return math.nan
    rank = max(1, math.ceil(pct / 100.0 * len(v)))
    return float(v[rank - 1])


def auto_weights(dte_calendar: int, trading_days: float = 252) -> tuple[float, float, float, float]:
    """Weights for (short, medium, long, 1-year) windows from calendar days to expiry."""
    td = max(1, pine_round(dte_calendar * trading_days / 365.0))
    if td <= 10:
        return (50.0, 30.0, 15.0, 5.0)
    if td <= 30:
        return (25.0, 40.0, 25.0, 10.0)
    if td <= 90:
        return (10.0, 25.0, 40.0, 25.0)
    return (5.0, 15.0, 30.0, 50.0)


@dataclass
class VolForecast:
    hv: dict                      # window -> realised vol (%)
    normal_low: float             # 25th percentile of medium-window vol over the lookback
    normal_median: float
    normal_high: float
    weights: tuple
    weighted: float               # before the pull toward normal
    forecast: float               # final forecast (%)
    medium_history: list = field(default_factory=list)  # medium-window vol over the lookback

    def iv_percentile(self, iv: float) -> float:
        """Share of past-year days whose medium-window vol was below this IV (0-100)."""
        h = [x for x in self.medium_history if not math.isnan(x)]
        if not h or iv is None or math.isnan(iv):
            return math.nan
        return 100.0 * sum(1 for x in h if x < iv) / len(h)


def forecast_volatility(
    close: pd.Series,
    dte: int,
    windows=(10, 20, 60, 250),
    trading_days: float = 252,
    lookback: int = 252,
    pull: float = 0.25,
    cap_k: float | None = None,
) -> VolForecast | None:
    """Return the forecast, or None if there is not enough price history."""
    ret = log_returns(close)
    needed = max(max(windows), windows[1] + lookback - 1) + 1
    if len(ret) < needed:
        return None
    if cap_k:
        ret = cap_returns(ret, cap_k, lookback)

    hv = {w: float(hv_series(ret, w, trading_days).iloc[-1]) for w in windows}
    medium = hv_series(ret, windows[1], trading_days).dropna()
    hist = medium.iloc[-lookback:].tolist()
    lo, mid, hi = nearest_rank(hist, 25), nearest_rank(hist, 50), nearest_rank(hist, 75)

    w = auto_weights(dte, trading_days)
    weighted = sum(wi * hv[win] for wi, win in zip(w, windows)) / sum(w)
    fc = weighted * (1 - pull) + mid * pull if pull > 0 else weighted
    return VolForecast(hv=hv, normal_low=lo, normal_median=mid, normal_high=hi,
                       weights=w, weighted=weighted, forecast=fc, medium_history=hist)


def corrected_forecast(forecast: float, capped: float) -> float:
    """The forecast with its habit of running high for volatile stocks taken out.

    The windows above include past earnings jumps, but the screen only picks options that expire before the next
    report, and volatile spells fade. So the forecast has averaged 52% where 46% followed (stocks at 35% or more,
    2008-2026). This starts from the midpoint of the forecast and its jump-capped version and pulls it slightly
    toward 27%, the point where nothing changes. Tested on years left out of the fit, it averaged 45% for the same
    cases and was the closer of the two 66% of the time. research/correct_forecast.py repeats the test.

    In Pine Script: 1.38 * math.pow(forecast * capped, 0.451)
    """
    return 1.38 * (forecast * capped) ** 0.451


def realised_vol_between(close: pd.Series, start, end, trading_days: float = 252) -> tuple[float, int]:
    """Annualised realised vol (%) of daily log returns after `start` up to and including `end`.

    Returns (vol, number_of_returns). Used to score past forecasts.
    """
    close = close.dropna()
    idx = pd.to_datetime(close.index).tz_localize(None).normalize()
    close = pd.Series(close.values, index=idx)
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    window = close[(close.index >= start) & (close.index <= end)]
    if len(window) < 2 or window.index[0] != start:
        # need the entry-day close as the starting point
        prior = close[close.index <= start]
        if prior.empty:
            return math.nan, 0
        window = pd.concat([prior.iloc[[-1]], close[(close.index > start) & (close.index <= end)]])
    ret = np.log(window / window.shift(1)).dropna()
    if len(ret) < 2:
        return math.nan, len(ret)
    return float(ret.std(ddof=1) * math.sqrt(trading_days) * 100.0), len(ret)
