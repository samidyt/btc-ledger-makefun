# BTC Ledger — Deterministic Trend Bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/samidyt/btc-ledger-makefun/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/samidyt/btc-ledger-makefun/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A deterministic trading bot for the [make.fun "BTC Ledger: Trade 14 Assets, Keep the Most BTC" bounty](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4).

It starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles, answering one decision per candle line. It is scored on final BTC × (1 − worst drawdown) over 288 candles. Nothing trades for real.

## How it decides

- **Enter** when the fast EMA (4 candles) sits at least 0.50% above the slow EMA (16 candles), after an 8-candle warm-up — buying 33% of total holdings, one entry per asset.
- **Exit the whole position** on the first of: a 4% trailing stop below the peak close since entry, a 2.5% stop-loss below the entry fill price, or the fast EMA falling at least 1.00% below the slow EMA.
- **Never trades on the last step** (an order decided there cannot fill).

Full rationale, parameters and backtest numbers: [STRATEGY.md](STRATEGY.md).

## Run it

Python 3.12+ (the grader uses 3.13), standard library only, no network:

```sh
python3 -P -s main.py < candles.ndjson
```

One JSON decision line out per candle line in, on stdout, flushed immediately. Pure integer arithmetic — no randomness, no wall clock — so two runs on the same candles give byte-identical answers, as the harness requires.

## Practice-window result

Graded locally on the kit's practice window (2026-12-01 → 2026-12-04, 288 steps) with an exact mirror of the house engine:

| | score | final BTC | worst drawdown | trades |
|---|---|---|---|---|
| This bot | **1.0514 BTC** | 1.0723 BTC | 1.95% | 5 |
| Buy-and-hold all three | 1.0544 BTC | 1.0809 BTC | 2.45% | 3 |
| House momentum baseline | 0.6209 BTC | 0.7880 BTC | 21.20% | 440 |
| Hold only | 1.0000 BTC | 1.0000 BTC | 0.00% | 0 |

The bot gives up ~0.3% of the practice window's upside against buy-and-hold in exchange for downside protection: on a mirrored (falling) version of the same window it scores 0.9211 vs buy-and-hold's 0.8220, and on the time-reversed window 0.9201 vs 0.8247. See STRATEGY.md for the full regime table.
