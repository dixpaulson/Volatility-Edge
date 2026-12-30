# Volatility Edge — 2026-12-30

Run 2026-12-30 12:40 ET · universe: 253 US stocks ≥ $50B (TradingView screener) · screened 36 · risk-free rate 4.31%

## Cheap: forecast above IV by ≥ 3 pts (buy-and-hedge side)

| Ticker | Price | Expiry (days) | IV | Forecast | Corrected forecast | Edge | Edge if jumps capped | IV vs past year | ATM put | Capital per contract* |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **AMD** | 476.30 | 2027-01-22 (23) | 58.7% | 83.5% | 71.7% | **+24.8** | +20.2 ✓ | above 42% of days | 28.90 | $25,937 |
| **BE** | 208.24 | 2027-01-29 (30) | 77.5% | 99.0% | 85.9% | **+21.5** | +20.1 ✓ | above 7% of days | 18.73 | $11,544 |
| **DELL** | 358.86 | 2027-01-22 (23) | 62.6% | 79.4% | 67.7% | **+16.8** | +10.3 ✓ | above 31% of days | 21.78 | $19,063 |
| **MRVL** | 158.51 | 2027-01-22 (23) | 64.5% | 80.5% | 70.0% | **+16.1** | +13.1 ✓ | above 32% of days | 10.60 | $8,733 |
| **NVDA** | 136.98 | 2027-02-05 (37) | 49.3% | 63.7% | 52.9% | **+14.5** | +1.9 | above 86% of days | 9.80 | $8,029 |
| **INTC** | 56.76 | 2027-01-22 (23) | 63.9% | 78.2% | 66.5% | **+14.3** | +7.4 ✓ | above 25% of days | 3.60 | $3,037 |
| **ORCL** | 113.68 | 2027-01-22 (23) | 51.5% | 63.1% | 56.8% | **+11.6** | +10.8 ✓ | above 34% of days | 5.95 | $6,022 |
| **LRCX** | 175.88 | 2027-01-22 (23) | 61.3% | 72.8% | 64.0% | **+11.4** | +9.0 ✓ | above 46% of days | 9.82 | $8,899 |
| **AVGO** | 395.25 | 2027-01-29 (30) | 41.4% | 52.4% | 47.6% | **+11.0** | +8.4 ✓ | above 43% of days | 17.38 | $20,071 |
| **HOOD** | 70.55 | 2027-01-29 (30) | 59.8% | 69.8% | 63.0% | **+10.0** | +9.8 ✓ | above 29% of days | 4.90 | $3,822 |
| **QCOM** | 160.88 | 2027-01-29 (30) | 45.8% | 54.3% | 48.7% | **+8.4** | +4.7 ✓ | above 46% of days | 7.58 | $8,017 |
| **SNDK** | 86.12 | 2027-02-05 (37) | 91.2% | 98.4% | 85.9% | **+7.2** | +6.0 ✓ | above 29% of days | 9.05 | $4,509 |
| **TSLA** | 384.03 | 2027-01-22 (23) | 39.9% | 46.4% | 41.6% | **+6.5** | +2.6 | above 40% of days | 14.77 | $19,877 |
| **HPE** | 49.52 | 2027-01-22 (23) | 55.3% | 60.7% | 53.4% | **+5.4** | +1.0 | above 46% of days | 2.74 | $2,723 |
| **PLTR** | 212.33 | 2027-01-29 (30) | 44.6% | 49.2% | 45.3% | **+4.6** | +2.9 | above 18% of days | 11.60 | $11,829 |

## Expensive: forecast below IV by ≥ 3 pts (selling side)

| Ticker | Price | Expiry (days) | IV | Forecast | Corrected forecast | Edge | Edge if jumps capped | IV vs past year | ATM put | Capital per contract* |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **BSX** | 45.43 | 2027-01-22 (23) | 35.0% | 29.3% | 27.4% | **-5.7** | -8.4 ✓ | above 47% of days | 1.82 | $2,575 |
| **CRM** | 154.74 | 2027-01-29 (30) | 39.7% | 35.1% | 33.3% | **-4.6** | -6.2 ✓ | above 36% of days | 6.90 | $8,017 |
| **KO** | 94.14 | 2027-01-29 (30) | 18.7% | 14.5% | 15.2% | **-4.2** | -4.3 ✓ | above 64% of days | 1.74 | $4,554 |
| **UBER** | 58.21 | 2027-01-29 (30) | 34.3% | 30.4% | 29.7% | **-3.9** | -4.2 ✓ | above 53% of days | 2.11 | $2,839 |

✓ = the edge survives when jump days are capped at 3× a normal day (less likely to be driven by one or two freak days).

Corrected forecast = the forecast without its habit of running high for volatile stocks, adjusted for the trading days left. Compare it with the IV.

*Capital per contract = one at-the-money put + enough shares to hedge it (the version you can run in a TFSA or at Wealthsimple, where shorting stock isn't available).

## Scorecard (forecasts checked after expiry)

No forecasts have reached expiry yet (74 logged). Results appear here once the first logged expiries pass.

## Skipped

| Reason | Stocks |
| --- | --- |
| bid-ask too wide | 122 |
| earnings inside every candidate expiry | 75 |
| open interest too low | 8 |
| no quotes within 10% of the money | 5 |
| not enough price history | 2 |
| no listed options | 2 |
| no strikes with both a call and a put | 2 |
| no price history | 1 |

---
Research tool, not trade advice. Expiries that include earnings are excluded, but other scheduled events (Fed days, product launches, legal rulings) are not. Check each name before trading.
