"""Markdown report, GitHub job summary and ntfy phone alert."""
from __future__ import annotations

import math
import os

import pandas as pd
import requests


def _f(x, fmt="{:.1f}", dash="—"):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return dash
    return dash if math.isnan(x) else fmt.format(x)


def _signed(x):
    return _f(x, "{:+.1f}")


def _table(df: pd.DataFrame) -> str:
    if df.empty:
        return "_None today._\n"
    head = ("| Ticker | Price | Expiry (days) | IV | Forecast | Corrected forecast | Edge | Edge if jumps capped | "
            "IV vs past year | ATM put | Capital per contract* |\n"
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n")
    lines = []
    for _, r in df.iterrows():
        robust = " ✓" if r.get("robust") else ""
        stale = " (stale)" if r.get("stale") else ""
        lines.append(
            f"| **{r['ticker']}** | {_f(r['spot'], '{:.2f}')} | {r['expiry']} ({int(r['dte'])}) | "
            f"{_f(r['iv'])}%{stale} | {_f(r['forecast'])}% | {_f(r.get('corrected_iv'))}% | **{_signed(r['edge'])}** | "
            f"{_signed(r['edge_capped'])}{robust} | above {_f(r['iv_pctile'], '{:.0f}')}% of days | "
            f"{_f(r['put_mid'], '{:.2f}')} | ${_f(r['capital'], '{:,.0f}')} |")
    return head + "\n".join(lines) + "\n"


def build_markdown(res: pd.DataFrame, meta: dict, summary: dict, cfg: dict) -> str:
    ok = res[res["status"] == "ok"]
    min_edge = cfg["signal"]["min_edge"]
    top = cfg["signal"]["top_n"]
    cheap = ok[ok["signal"] == "cheap"].sort_values("edge", ascending=False).head(top)
    rich = ok[ok["signal"] == "expensive"].sort_values("edge").head(top)
    skipped = res[res["status"] != "ok"]["reason"].value_counts()

    md = [f"# Volatility Edge — {meta['data_date']}",
          "",
          f"Run {meta['run_time']} · universe: {meta['universe_n']} US stocks ≥ "
          f"${cfg['universe']['min_market_cap'] / 1e9:.0f}B ({meta['universe_source']}) · "
          f"screened {len(ok)} · risk-free rate {meta['rate'] * 100:.2f}%",
          ""]
    if meta.get("note"):
        md += [f"> {meta['note']}", ""]
    md += [f"## Cheap: forecast above IV by ≥ {min_edge:g} pts (buy-and-hedge side)", "", _table(cheap),
           f"## Expensive: forecast below IV by ≥ {min_edge:g} pts (selling side)", "", _table(rich),
           "✓ = the edge survives when jump days are capped at "
           f"{cfg['forecast']['jump_cap']:g}× a normal day (less likely to be driven by one or two freak days).",
           "",
           "Corrected forecast = the forecast without its habit of running high for volatile stocks, adjusted for the "
           "trading days left. Compare it with the IV.",
           "",
           "*Capital per contract = one at-the-money put + enough shares to hedge it "
           "(the version you can run in a TFSA or at Wealthsimple, where shorting stock isn't available).",
           "",
           "## Scorecard (forecasts checked after expiry)", "", scorecard_text(summary), ""]
    if len(skipped):
        md += ["## Skipped", "", "| Reason | Stocks |", "| --- | --- |"]
        md += [f"| {k} | {v} |" for k, v in skipped.items()]
        md.append("")
    md += ["---",
           "Research tool, not trade advice. Expiries that include earnings are excluded, but other "
           "scheduled events (Fed days, product launches, legal rulings) are not. Check each name before trading."]
    return "\n".join(md) + "\n"


def scorecard_text(s: dict) -> str:
    if not s.get("scored"):
        return (f"No forecasts have reached expiry yet ({s.get('logged', 0)} logged). "
                "Results appear here once the first logged expiries pass.")
    lines = [f"- Scored forecasts: **{s['scored']}** (of {s['logged']} logged)",
             f"- Average miss: your forecast **{_f(s['forecast_mae'])} pts** vs the IV **{_f(s['iv_mae'])} pts**",
             f"- Your forecast was closer than the IV **{_f(s['forecast_closer_pct'], '{:.0f}')}%** of the time"]
    if s.get("corrected_mae") is not None:
        lines.append(f"- Corrected forecast: average miss **{_f(s['corrected_mae'])} pts**, closer than the IV "
                     f"**{_f(s['corrected_closer_pct'], '{:.0f}')}%** of the time")
    if s.get("cheap_n"):
        lines.append(f"- \"Cheap\" calls: {s['cheap_n']}, realised vol beat IV **{_f(s['cheap_hit_pct'], '{:.0f}')}%** "
                     f"of the time (average gap {_signed(s['cheap_avg_gap'])} pts)")
    if s.get("rich_n"):
        lines.append(f"- \"Expensive\" calls: {s['rich_n']}, realised vol came in under IV "
                     f"**{_f(s['rich_hit_pct'], '{:.0f}')}%** of the time (average gap {_signed(s['rich_avg_gap'])} pts)")
    return "\n".join(lines)


def write_job_summary(markdown: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(markdown)


def send_ntfy(res: pd.DataFrame, meta: dict, cfg: dict, log=print) -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    ok = res[res["status"] == "ok"]
    n = cfg["signal"]["alert_n"]
    cheap = ok[ok["signal"] == "cheap"].sort_values("edge", ascending=False).head(n)
    rich = ok[ok["signal"] == "expensive"].sort_values("edge").head(n)

    def line(df):
        return ", ".join(f"{r.ticker} {r.edge:+.1f}{'✓' if r.robust else ''}" for r in df.itertuples()) or "none"

    body = f"Cheap: {line(cheap)}\nExpensive: {line(rich)}"
    title = f"Vol Edge {meta['data_date']}: {int((ok['signal'] == 'cheap').sum())} cheap, " \
            f"{int((ok['signal'] == 'expensive').sum())} expensive"
    headers = {"Title": title.encode("utf-8"), "Tags": "chart_with_upwards_trend"}
    repo, server = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    if repo:
        headers["Click"] = f"{server}/{repo}/blob/main/reports/latest.md"
    try:
        requests.post(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"), headers=headers, timeout=15)
    except Exception as exc:
        log(f"! ntfy alert failed: {exc}")
