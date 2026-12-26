"""Fundamentals and the inputs for fair value. The fair value itself is worked out in the page, so its sliders stay live.

Earnings basis: analysts' ("street") EPS, because the estimates are on that basis. Past years come from the
income statement without one-offs, scaled once so the last reported year matches the street figure. That
keeps a one-time gain (say, a marked-up stake in another company) from making a stock look cheap.
"""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pandas as pd


def raw(x):
    if isinstance(x, dict):
        x = x.get("raw")
    return x if isinstance(x, (int, float)) and math.isfinite(x) else None


def last(d: dict | None):
    return list(d.values())[-1] if d else None


def ratio(a, b, nd: int = 4):
    return round(a / b, nd) if a is not None and b not in (None, 0) else None


def _date(s: str) -> dt.date:
    return dt.date.fromisoformat(s[:10])


def _years(d: dt.date, n: int) -> dt.date:
    """Same day n years away (29 February becomes the 28th)."""
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


# ------------------------------------------------------------------ earnings path
def earnings_path(quote: dict, st: dict, fx: dict, today: dt.date, reit: bool) -> dict | None:
    """EPS in US dollars by fiscal year: past years, this year's estimate, next year's estimate."""
    trend = {x["period"]: x for x in (quote.get("earningsTrend") or {}).get("trend", [])}
    y0, y1 = trend.get("0y"), trend.get("+1y")
    if not y0 or not y1 or not y0.get("endDate"):
        return None
    ee0, ee1 = y0["earningsEstimate"], y1["earningsEstimate"]
    k = fx.get(ee0.get("earningsCurrency") or "USD", None)
    if k is None:
        return None
    e0, e1, prev = raw(ee0.get("avg")), raw(ee1.get("avg")), raw(ee0.get("yearAgoEps"))
    if e0 is None or e1 is None:
        return None
    r0, r1 = raw((y0.get("revenueEstimate") or {}).get("avg")), raw((y1.get("revenueEstimate") or {}).get("avg"))
    rprev = raw((y0.get("revenueEstimate") or {}).get("yearAgoRevenue"))
    end0 = _date(y0["endDate"])
    ttm_rev = raw((quote.get("financialData") or {}).get("totalRevenue"))
    # Just after a year is reported, Yahoo rolls the numbers forward but can leave the old end date on them.
    if end0 < today and rprev and ttm_rev and abs(ttm_rev / rprev - 1) < .02:
        end0 = _years(end0, 1)
    if e0 > 0 and e1 < .6 * e0 and r0 and r1 and r1 > r0 and not (prev and 0 < prev < e1):
        e1 = None  # below last year too while sales grow: mixed reporting bases in the feed, so next year is unusable
    end1 = _years(end0, 1)
    endp = _years(end0, -1)

    inc, shares = st.get("income_y") or {}, (st.get("income_y") or {}).get("DilutedAverageShares") or {}
    norm = {d: v / shares[d] for d, v in (inc.get("NormalizedIncome") or {}).items() if shares.get(d)}
    rep = dict(inc.get("DilutedEPS") or {})
    basis = "street"
    if reit:  # depreciation makes EPS meaningless for property companies: use operating cash flow per share
        ocf = (st.get("cash_y") or {}).get("OperatingCashFlow") or {}
        rep = norm = {d: v / shares[d] for d, v in ocf.items() if shares.get(d)}
        basis = "cash"

    def near(d: dict, when: dt.date):
        for key, v in d.items():
            if abs((_date(key) - when).days) <= 25:
                return v
        return None

    pts: dict[dt.date, float] = {}
    cash_g = None
    if reit:
        base = near(norm, endp)
        if not base or base <= 0:
            return None
        pts = {_date(d): v for d, v in norm.items()}
        first_d, first_v = min(pts), pts[min(pts)]
        years = (endp - first_d).days / 365.25
        # property companies grow by issuing shares, so revenue growth overstates growth per share
        cash_g = max(0.0, min(.08, (base / first_v) ** (1 / years) - 1)) if years > 1 and first_v > 0 else .03
        e0, e1 = base * (1 + cash_g), base * (1 + cash_g) ** 2
        k = fx.get((quote.get("financialData") or {}).get("financialCurrency") or "USD", 1.0)
    elif prev and prev > 0:
        best = None
        it = st.get("income_t") or {}
        tsh = last(it.get("DilutedAverageShares")) or last((st.get("income_q") or {}).get("DilutedAverageShares"))
        ttm = {id(norm): it.get("NormalizedIncome"), id(rep): it.get("DilutedEPS")}
        for series in (norm, rep):
            v = near(series, endp)
            if v is None and ttm[id(series)]:  # year just ended and not in the annual table yet: use the last 12 months
                d, x = list(ttm[id(series)].items())[-1]
                if abs((_date(d) - endp).days) <= 100:
                    v = x / tsh if series is norm and tsh else x if series is rep else None
            if v and v > 0:
                c = prev / v
                if .4 <= c <= 3 and (best is None or abs(math.log(c)) < abs(math.log(best[0]))):
                    best = (c, series)
        if best:
            pts = {_date(d): v * best[0] for d, v in best[1].items() if _date(d) <= endp + dt.timedelta(days=25)}
        pts = {d: v for d, v in pts.items() if abs((d - endp).days) > 25}
        pts[endp] = prev
    elif prev is not None:
        pts[endp] = prev
    spike = None
    if e1 is not None and prev and 0 < prev < e1 < .92 * e0 and not reit:
        # This year sticks out above both neighbours (a one-time gain or a price spike): keep it out of the trend.
        spike, e0 = [end0.isoformat(), round(e0 * k, 4)], math.sqrt(prev * e1)
    pts[end0] = e0
    if e1 is not None:
        pts[end1] = e1
    path = sorted((d, v * k) for d, v in pts.items())
    w0 = max(0.0, min(1.0, (end0 - today).days / 365))
    ntm = (w0 * e0 + (1 - w0) * (e1 if e1 is not None else e0)) * k
    past = [v for d, v in path if d <= endp + dt.timedelta(days=25)][-3:]
    good = [v for v in past if v > 0]
    peak = None  # next year's EPS against the average of the last three reported years; 99 = barely any profitable years
    if ntm > 0 and len(past) == 3:
        peak = round(ntm / (sum(good) / len(good)), 1) if len(good) >= 2 else 99
    return {"path": path, "ntm": ntm, "actual_to": endp, "basis": basis, "spike": spike, "cash_g": cash_g,
            "peak": peak,
            "g_eps": e1 / e0 - 1 if e1 is not None and e0 > 0 else None,
            "g_rev": r1 / r0 - 1 if r0 and r1 else None, "fy0": end0.isoformat()}


def pe_band(path: list[tuple[dt.date, float]], close: pd.Series) -> dict | None:
    """Range of price / next-12-month EPS since the first year on file, using what EPS turned out to be."""
    if len(path) < 4:
        return None
    x = np.array([d.toordinal() for d, _ in path], float)
    y = np.array([v for _, v in path], float)
    s = close[close.index >= pd.Timestamp(path[0][0]) - pd.Timedelta(days=365)]
    ords = np.array([d.toordinal() for d in s.index.date], float)
    ahead = ords + 365
    ok = ahead <= x[-1] + 1
    fwd = np.interp(ahead, x, y)
    good = ok & (fwd > 0)
    if good.sum() < 500 or good.sum() < .7 * ok.sum():
        return None
    good &= fwd > .25 * np.median(fwd[good])  # EPS barely above zero gives meaningless multiples
    pe = s.to_numpy(float)[good] / fwd[good]
    if np.median(pe) > 120:
        return None
    lo, mid, hi = np.percentile(pe, [10, 50, 90])
    return {"lo": round(float(lo), 2), "mid": round(float(mid), 2), "hi": round(float(hi), 2),
            "from": s.index[good][0].date().isoformat()}


# ------------------------------------------------------------------ fundamentals
def fundamentals(quote: dict, st: dict, price: float, close: pd.Series, fx: dict, today: dt.date) -> dict:
    fin, key, det = quote.get("financialData") or {}, quote.get("defaultKeyStatistics") or {}, quote.get("summaryDetail") or {}
    prof, cal = quote.get("assetProfile") or {}, (quote.get("calendarEvents") or {}).get("earnings") or {}
    sector = prof.get("sector")
    bank, reit = sector == "Financial Services", sector == "Real Estate"
    k = fx.get(fin.get("financialCurrency") or "USD", 1.0)
    iy, iq, it = st.get("income_y") or {}, st.get("income_q") or {}, st.get("income_t") or {}
    cy, ct, bq = st.get("cash_y") or {}, st.get("cash_t") or {}, st.get("bal_q") or {}
    mcap = raw(det.get("marketCap")) or raw((quote.get("price") or {}).get("marketCap"))
    rev = last(it.get("TotalRevenue")) or raw(fin.get("totalRevenue"))
    fcf = last(ct.get("FreeCashFlow"))
    sbc = last(ct.get("StockBasedCompensation")) or last(cy.get("StockBasedCompensation"))
    ebit, ebitda = last(it.get("EBIT")), last(it.get("EBITDA")) or raw(fin.get("ebitda"))
    interest = last(it.get("InterestExpense")) or last(iy.get("InterestExpense"))
    debt = last(bq.get("TotalDebt")) if bq.get("TotalDebt") else raw(fin.get("totalDebt"))
    cash = last(bq.get("CashCashEquivalentsAndShortTermInvestments")) or raw(fin.get("totalCash"))
    ic = list((bq.get("InvestedCapital") or {}).values())
    tax, pre = last(it.get("TaxProvision")), last(it.get("PretaxIncome"))
    trate = max(0.0, min(.35, tax / pre)) if tax is not None and pre and pre > 0 else .21
    roic = None
    if ebit is not None and ic and not bank:
        avg = (ic[-1] + ic[0]) / 2 if len(ic) > 1 else ic[-1]
        roic = round(ebit * (1 - trate) / avg, 4) if avg and avg > 0 else None
    sh = list((iq.get("DilutedAverageShares") or {}).items())
    shr = None
    if len(sh) >= 5 and sh[-5][1] and 330 <= (_date(sh[-1][0]) - _date(sh[-5][0])).days <= 400:
        shr = round(sh[-1][1] / sh[-5][1] - 1, 4)
        shr = None if abs(shr) > .4 else shr  # a listing or merger, not a buyback
    rv = list((iy.get("TotalRevenue") or {}).values())
    cagr = round((rv[-1] / rv[0]) ** (1 / (len(rv) - 1)) - 1, 4) if len(rv) >= 3 and rv[0] > 0 and rv[-1] > 0 else None

    ep = earnings_path(quote, st, fx, today, reit)
    band = pe_band(ep["path"], close) if ep else None
    ntm = ep["ntm"] if ep else None
    out = {"sector": sector, "industry": prof.get("industry"), "country": prof.get("country"), "mcap": mcap,
           "cur": fin.get("financialCurrency"), "beta": raw(key.get("beta")),
           "pe": raw(det.get("trailingPE")), "eps": raw(key.get("trailingEps")),
           "fpe": round(price / ntm, 2) if ntm and ntm > 0 else None,
           "ps": raw(det.get("priceToSalesTrailing12Months")), "pb": raw(key.get("priceToBook")),
           "eve": None if bank else raw(key.get("enterpriseToEbitda")),
           "fcfy": None if bank or fcf is None or not mcap else round(fcf * k / mcap, 4),
           "fcfm": None if bank else ratio(fcf, rev), "sbcm": ratio(sbc, rev),
           "gm": None if bank else raw(fin.get("grossMargins")), "om": raw(fin.get("operatingMargins")), "nm": raw(fin.get("profitMargins")),
           "roe": raw(fin.get("returnOnEquity")), "roic": roic,
           "rg": raw(fin.get("revenueGrowth")), "eg": raw(fin.get("earningsGrowth")), "rcagr": cagr,
           "nde": None if bank or not ebitda or ebitda <= 0 or debt is None else round((debt - (cash or 0)) / ebitda, 2),
           "cr": None if bank else raw(fin.get("currentRatio")),
           "icov": None if bank or ebit is None or not interest or interest <= 0 else round(ebit / interest, 1),
           "dy": raw(det.get("dividendYield")) or 0.0, "dy5": raw(det.get("fiveYearAvgDividendYield")),
           "pay": raw(det.get("payoutRatio")), "shr": shr,
           "ins": raw(key.get("heldPercentInsiders")), "inst": raw(key.get("heldPercentInstitutions"))}
    if out["dy5"] is not None:
        out["dy5"] = round(out["dy5"] / 100, 4)
    if ep:
        x = [d.toordinal() for d, _ in ep["path"]]
        y = [v for _, v in ep["path"]]
        t0 = today.toordinal()
        now_, ago = float(np.interp(t0, x, y)), float(np.interp(t0 - 365, x, y))
        out.update(ntm=round(ntm, 4), epsnow=round(now_, 4), basis=ep["basis"], fy0=ep["fy0"],
                   epsg1=round(now_ / ago - 1, 4) if ago > 0 and x[0] <= t0 - 365 else None,
                   geps=round(ep["g_eps"], 4) if ep["g_eps"] is not None else None,
                   grev=round(ep["g_rev"], 4) if ep["g_rev"] is not None else None,
                   path=[[d.isoformat(), round(v, 4)] for d, v in ep["path"]], actual_to=ep["actual_to"].isoformat(),
                   spike=ep["spike"], peak=ep["peak"])
        if band:
            out["band"] = band
        # five-year growth: the middle one of next year's EPS growth, next year's sales growth and past sales growth
        gs = [g for g in (min(.4, max(-.1, ep["g_eps"])) if ep["g_eps"] is not None else None, ep["g_rev"], cagr) if g is not None]
        if ep["cash_g"] is not None:
            out["g"] = round(ep["cash_g"], 4)
        elif gs:
            out["g"] = round(max(0.0, min(.20, float(np.median(gs)))), 4)
    # estimate revisions and surprises
    tr = {x["period"]: x for x in (quote.get("earningsTrend") or {}).get("trend", [])}
    y1 = tr.get("+1y") or {}
    et = y1.get("epsTrend") or {}
    cur, old = raw(et.get("current")), raw(et.get("90daysAgo"))
    out["rev90"] = round(cur / old - 1, 4) if cur is not None and old and old > 0 else None
    rvn = [(tr.get(p) or {}).get("epsRevisions") or {} for p in ("0y", "+1y")]
    out["revup"] = sum(int(raw(r.get("upLast30days")) or 0) for r in rvn)
    out["revdn"] = sum(int(raw(r.get("downLast30days")) or 0) for r in rvn)
    q = []
    for h in (quote.get("earningsHistory") or {}).get("history", []):
        a, e, d = raw(h.get("epsActual")), raw(h.get("epsEstimate")), raw(h.get("quarter"))
        if a is not None and e is not None and d:
            q.append([dt.datetime.fromtimestamp(d, dt.timezone.utc).date().isoformat(), a, e])
    out["surprises"] = q[-5:]
    ed = [x for x in (cal.get("earningsDate") or []) if x]
    ed = [dt.datetime.fromtimestamp(raw(x) if isinstance(x, dict) else x, dt.timezone.utc).date() for x in ed]
    ed = [d for d in ed if d >= today]
    out["earn"], out["earn_est"] = (min(ed).isoformat() if ed else None), bool(cal.get("isEarningsDateEstimate"))
    # yearly bars for the stock page, in US dollars
    fy = sorted(set(iy.get("TotalRevenue") or {}))
    out["years"] = [[d, *(None if (v := (src.get(name) or {}).get(d)) is None else round(v * k / 1e9, 3)
                          for src, name in ((iy, "TotalRevenue"), (iy, "NetIncomeCommonStockholders"), (cy, "FreeCashFlow")))] for d in fy]
    return out
