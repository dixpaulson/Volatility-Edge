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
   A **corrected forecast** sits beside it. The forecast runs high for volatile stocks, because it includes past earnings jumps while the options picked expire before the next report. From 2008 to 2026 it averaged 52% for stocks at 35% or more, and 46% followed. The corrected one, `1.38 × (forecast × jump-capped forecast)^0.451`, averaged 45%. It is then adjusted for the trading days left, so options that span holidays don't look cheap. `python -m research.correct_forecast` repeats the test.
4. **Expiry**: within 21–60 days and **ending before the next earnings date**. The standard monthly expiry (third Friday) is preferred when it's within two weeks of 35 days, because that's where most of the open interest sits. Otherwise the expiry closest to 35 days is used. If the first choice's quotes fail the liquidity filters, the next one is tried.
5. **Implied volatility**: solved from the bid/ask mid of the at-the-money call and put with Black-Scholes, interpolated to the forward price. Yahoo's own IV field is kept only for reference.
6. **Filters**: skip if the at-the-money bid–ask spread is wider than 10% or open interest is under 100.
7. **Outputs** (committed to the repo):
   - `reports/latest.md`: the cheap and expensive lists (also shown on each Actions run page)
   - `data/screens/YYYY-MM-DD.csv`: every stock, including the reason any were skipped
   - `data/logbook.csv`: every forecast and IV, for the scorecard

## The scorecard: is there really an edge?

Each day's forecasts and IVs go into `data/logbook.csv`. Once an option's expiry passes, the screen measures the volatility the stock **actually** delivered and checks:

- whether your forecast, the corrected forecast or the IV was closer, on average;
- how often "cheap" calls were followed by realised volatility above the IV, and "expensive" calls by realised volatility below it.

Give it 2–3 months before trusting it. If the forecast isn't beating the IV, the lists are just noise.

## Reading the report

| Column | Meaning |
| --- | --- |
| IV | At-the-money implied volatility for the chosen expiry |
| Forecast | Your realised-volatility forecast for the same period |
| Corrected forecast | The forecast without its habit of running high for volatile stocks, for the trading days left. Compare it with the IV. |
| Edge | Forecast − IV, in vol points (the original forecast) |
| Edge if jumps capped | The same with freak days capped; ✓ means the signal survives |
| IV vs past year | Share of the past year's days with 20-day volatility below today's IV |
| Capital per contract | One at-the-money put + the shares needed to hedge it (works in a TFSA, no shorting) |

## Dashboard

An interactive website for the same list of stocks, rebuilt every weekday evening by the *Dashboard* workflow:

- **Today**: new EMA 50/200 crosses, stocks about to cross, stocks at a ±2σ or ±3σ line
- **Shortlist**: stocks and options that pass three fixed rules, the case for and against each one, and a record of how past picks did
- **Put spreads**: large stocks that fit the put credit spread checklist, closest to an entry first, with the best spreads and scenarios for the first five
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
| `dashboard/shortlist.js` | The Shortlist's rules, its arguments for and against, and its record |
| `data/picks.csv`, `data/option_picks.csv`, `data/members.csv` | Every pick with its results, and which stocks were on the list when. Written by the workflow, so don't edit them. |
| `run_spreads.py`, `vol_edge/spreads.py`, `vol_edge/occ.py` | The Put spreads list: the daily run, the rules, and option volumes |
| `data/spreads/` | The latest Put spreads list, its stocks and their option volumes. Written by the workflow. |
| `research/` | The tests behind the figures quoted on the site |
| `site/model.js` | Fair value, colour thresholds and scores. Change a threshold here and every page follows. |
| `site/app.js`, `site/charts.js`, `site/style.css` | The pages |

To see it locally: `python -m dashboard.build`, `node dashboard/shortlist.js --log cache` (a practice log, so the real record stays untouched), then `python -m http.server -d site` and open http://localhost:8000.

**First-time setup:** Settings → Pages → Source → **GitHub Actions**. After that the workflow publishes by itself. The site is public, like this repo.

## Put spreads

`run_spreads.py` runs with the daily screen, while quotes are live, and writes `data/spreads/latest.json`. The page reads that file straight from the repo, so the list is up within minutes of the run and doesn't wait for the evening rebuild.

1. **Stocks:** every US listing worth US$30B or more, including ADRs such as TSM and ASML. TradingView doesn't count those as primary listings, so the rest of the site leaves them out. They need a rising 200-week average, implied volatility of 30–55%, and busy options. Volumes come from the Options Clearing Corporation's monthly file.
2. **Order:** closest to the 200-week average first. From 5% below it to 10% above counts as near support. There, a bounce over five sessions and raised volatility move a stock up.
3. **Spreads:** about 30 days out, ending before earnings, a 70–80% chance of profit, at most $5 wide and a $500 loss per contract.

If Yahoo refuses too many requests, the run stops and the last list stays up. Stocks it couldn't read are named on the page. Outside market hours, `python run_spreads.py --force` uses the closing quotes, which are wide.

`python -m research.put_spreads` replays the rules since 2006. Near support won 70% of the time, against 67% for any week. Waiting for a bounce or raised volatility added nothing.

## Settings

Edit `config.toml` and commit. The main ones:

| Setting | Default | What it does |
| --- | --- | --- |
| `universe.min_market_cap` | 50B | Size cut-off |
| `options.target_dte` / `min_dte` / `max_dte` | 35 / 21 / 60 | Which expiry to compare |
| `forecast.pull_toward_normal` | 0.25 | How much to assume volatility reverts to normal |
| `signal.min_edge` | 3.0 | Vol points needed to call something cheap or expensive |
| `options.max_rel_spread` | 0.10 | Liquidity filter |
| `spreads.min_market_cap` | 30B | Size cut-off for the Put spreads page |
| `spreads.max_loss` / `max_width` | 500 / 5 | Largest loss per contract and distance between strikes, in US$ |
| `spreads.pop` | 0.70 to 0.80 | Chance of profit to aim for |
| `spreads.option_volume` | 100k, 25k, 5k | The levels offered on the page. It opens on the first. |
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
