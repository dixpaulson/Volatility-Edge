# Volatility Edge

A daily screen that compares each large US stock's **realised-volatility forecast** with the **implied volatility (IV)** of its options, Natenberg-style:

- forecast **above** IV → options look **cheap** (buy-and-hedge side)
- forecast **below** IV → options look **expensive** (selling side: covered calls, credit spreads)
- within the minimum edge → **no edge**

It runs on GitHub Actions every weekday before the close and writes the results to this repo. It can also send a phone alert through ntfy.

The forecast uses the same maths as the **Vol Edge Dashboard** TradingView indicator (`tradingview/Vol Edge Dashboard.pine`), so the screen and your chart agree.

## What it does each day

1. **Universe**: every US-listed stock and ADR with a market cap ≥ US$50B, pulled from TradingView's screener (cached to `data/universe.csv` in case the screener is unreachable).
2. **Price history**: 2 years of daily closes from Yahoo Finance.
3. **Forecast**: realised volatility over 10, 20, 60 and 250 days, weighted by the option's life and pulled 25% toward the stock's normal level (the median of its 20-day volatility over the past year). It is computed twice, once with jump days capped at 3× a normal day as a robustness check.
4. **Expiry**: within 21–60 days and **ending before the next earnings date**. The standard monthly expiry (third Friday) is preferred when it's within two weeks of 35 days, because that's where most of the open interest sits. Otherwise the expiry closest to 35 days is used. If the first choice's quotes fail the liquidity filters, the next one is tried.
5. **Implied volatility**: solved from the bid/ask mid of the at-the-money call and put with Black-Scholes, interpolated to the forward price. Yahoo's own IV field is kept only for reference.
6. **Filters**: skip if the at-the-money bid–ask spread is wider than 10% or open interest is under 100.
7. **Outputs** (committed to the repo):
   - `reports/latest.md`: the cheap and expensive lists (also shown on each Actions run page)
   - `data/screens/YYYY-MM-DD.csv`: every stock, including the reason any were skipped
   - `data/logbook.csv`: every forecast and IV, for the scorecard

## The scorecard: is there really an edge?

Each day's forecasts and IVs go into `data/logbook.csv`. Once an option's expiry passes, the screen measures the volatility the stock **actually** delivered and checks:

- whether your forecast or the IV was closer, on average;
- how often "cheap" calls were followed by realised volatility above the IV, and "expensive" calls by realised volatility below it.

Give it 2–3 months before trusting it. If the forecast isn't beating the IV, the lists are just noise.

## Reading the report

| Column | Meaning |
| --- | --- |
| IV | At-the-money implied volatility for the chosen expiry |
| Forecast | Your realised-volatility forecast for the same period |
| Edge | Forecast − IV, in vol points |
| Edge if jumps capped | The same with freak days capped; ✓ means the signal survives |
| IV vs past year | Share of the past year's days with 20-day volatility below today's IV |
| Capital per contract | One at-the-money put + the shares needed to hedge it (works in a TFSA, no shorting) |

## Dashboard

An interactive website for the same list of stocks, rebuilt every weekday evening by the *Dashboard* workflow:

- **Today**: new EMA 50/200 crosses, stocks about to cross, stocks at a ±2σ or ±3σ line
- **Screener**: ready-made screens, your own filters, saved screens, sortable columns, *Copy for TradingView*
- **EMA crosses** and **2,500-day**: what crossed, what is close, and what followed past signals
- **Fundamentals**: colour-coded numbers and a fair value you can change with sliders
- **A page per stock**: charts, fair value by method, EPS support, headlines, analysts, short interest, options reading

How each number is worked out is on the site's *Method* page. The code:

| Where | What |
| --- | --- |
| `dashboard/fetch.py` | Yahoo and Reddit downloads, with the last good answer kept per stock |
| `dashboard/trend.py` | EMAs, crosses, 2,500-day channel and bands, past-signal checks |
| `dashboard/value.py` | Fundamentals, earnings path, usual P/E range |
| `dashboard/sentiment.py` | Headline tone, analysts, short interest |
| `dashboard/build.py` | Writes `site/data/` |
| `site/model.js` | Fair value, colour thresholds and scores. Change a threshold here and every page follows. |
| `site/app.js`, `site/charts.js`, `site/style.css` | The pages |

To see it locally: `python -m dashboard.build`, then `python -m http.server -d site` and open http://localhost:8000.

**First-time setup:** Settings → Pages → Source → **GitHub Actions**. After that the workflow publishes by itself. The site is public, like this repo.

## Settings

Edit `config.toml` and commit. The main ones:

| Setting | Default | What it does |
| --- | --- | --- |
| `universe.min_market_cap` | 50B | Size cut-off |
| `options.target_dte` / `min_dte` / `max_dte` | 35 / 21 / 60 | Which expiry to compare |
| `forecast.pull_toward_normal` | 0.25 | How much to assume volatility reverts to normal |
| `signal.min_edge` | 3.0 | Vol points needed to call something cheap or expensive |
| `options.max_rel_spread` | 0.10 | Liquidity filter |
| `dashboard.reddit` | true | Show Reddit mentions on the website |

## Phone alerts (optional)

1. Pick a topic name that's hard to guess, for example `vol-edge-<something random>`, and subscribe to it in the ntfy app.
2. In this repo: **Settings → Secrets and variables → Actions → New repository secret**, name `NTFY_TOPIC`, value = your topic.

Each run then sends the top names on both lists; tapping the alert opens the report.

## Running it

- **Automatically**: once each trading day, between 11 am ET and 15 minutes before the close, while option quotes are live. GitHub starts scheduled jobs hours late, so the workflow asks for a start every half hour from early morning; the first one inside that window runs the screen and the rest stop within seconds. Holidays are skipped.
- **Manually**: Actions → *Daily screen* → *Run workflow*. Tick **force** to run outside market hours. Forced runs use last-trade prices where bids and asks are empty, are marked *stale*, and are never added to the logbook.
- **Locally**: `pip install -r requirements.txt`, then `python run_screen.py` (add `--force` and/or `--limit 20`).
- **Tests**: `python -m pytest -q`

## Limits

- Yahoo data comes through `yfinance`, an unofficial library. Quotes can be delayed about 15 minutes, and Yahoo sometimes rate-limits or changes its site. If runs start failing, update `yfinance` first.
- The earnings filter relies on Yahoo's calendar. Other scheduled events (Fed days, product launches, court rulings) are **not** filtered out.
- A full run makes roughly 750 Yahoo requests and takes 10–20 minutes. That's well within the free GitHub Actions minutes for a private repo.
- This is a research tool, not trade advice.
