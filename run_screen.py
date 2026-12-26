"""Run the daily Volatility Edge screen.

    python run_screen.py            # normal daily run
    python run_screen.py --force    # run even if the market is closed (uses last session's quotes; not logged)
    python run_screen.py --limit 20 # quick test on the 20 largest stocks
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import tomllib
from pathlib import Path

import pandas as pd

from vol_edge import market_data as md
from vol_edge import report, scorecard
from vol_edge.options import ET
from vol_edge.screen import run_screen
from vol_edge.session import is_open
from vol_edge.universe import load_universe

ROOT = Path(__file__).resolve().parent
DATA, REPORTS = ROOT / "data", ROOT / "reports"


def log(msg: str) -> None:
    print(msg, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="run even if the market is closed")
    ap.add_argument("--limit", type=int, default=0, help="only screen the N largest stocks")
    args = ap.parse_args()

    cfg = tomllib.loads((ROOT / "config.toml").read_text())
    now = dt.datetime.now(ET)
    log(f"Volatility Edge screen · {now:%Y-%m-%d %H:%M} ET")
    if not is_open(now) and not args.force:
        log("The market is closed, so option quotes are not live. Nothing to do. Use --force to run anyway.")
        return 0

    universe, source = load_universe(cfg["universe"], DATA / "universe.csv", log)
    if args.limit:
        universe = universe.head(args.limit)
    log(f"Universe: {len(universe)} stocks from {source}")

    tickers = list(universe["yahoo"]) + [md.RATE_SYMBOL]
    history = md.download_history(tickers, period=cfg["data"]["history_period"])
    log(f"Price history for {len(history) - (md.RATE_SYMBOL in history)} stocks")
    r = md.risk_free_rate(history, cfg["options"]["risk_free_fallback"])

    # Was there a session today? Look at the share of stocks with a bar dated today.
    today = now.date()
    dated_today = sum(1 for t, df in history.items() if t != md.RATE_SYMBOL and df.index[-1].date() == today)
    session_today = is_open(now) and dated_today >= 0.5 * max(1, len(history) - 1)
    note = ""
    if not session_today:
        if not args.force:
            log("No trading session today (holiday). Nothing to do. Use --force to run anyway.")
            return 0
        note = ("Forced run outside market hours: option quotes may be stale, and last-trade prices are used "
                "where bid/ask are missing (marked 'stale'). These results are not added to the logbook.")
    allow_last = not session_today

    res = run_screen(universe, history, now, r, cfg, allow_last_price=allow_last,
                     workers=cfg["data"]["workers"], log=log)
    ok = res[res["status"] == "ok"]
    data_date = ok["data_date"].mode().iat[0] if not ok.empty else today.isoformat()
    log(f"Screened {len(ok)} of {len(res)}: {int((ok['signal'] == 'cheap').sum())} cheap, "
        f"{int((ok['signal'] == 'expensive').sum())} expensive")

    (DATA / "screens").mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    suffix = "" if session_today else "-forced"
    res.sort_values(["status", "edge"], ascending=[True, False]).to_csv(
        DATA / "screens" / f"{data_date}{suffix}.csv", index=False)

    # Logbook + scorecard (regular sessions only, so stale weekend quotes never pollute the test).
    log_path = DATA / "logbook.csv"
    book = scorecard.load_logbook(log_path)
    if session_today and not ok.empty:
        book = scorecard.upsert(book, ok.assign(data_date=ok["data_date"]))
    book = scorecard.score(book, history, pd.Timestamp(data_date))
    book.to_csv(log_path, index=False)
    summary = scorecard.summarise(book)

    meta = {"data_date": data_date, "run_time": f"{now:%Y-%m-%d %H:%M} ET", "universe_n": len(universe),
            "universe_source": source, "rate": r, "note": note}
    markdown = report.build_markdown(res, meta, summary, cfg)
    (REPORTS / "latest.md").write_text(markdown, encoding="utf-8")
    report.write_job_summary(markdown)
    report.send_ntfy(res, meta, cfg, log)
    log("Report written to reports/latest.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
