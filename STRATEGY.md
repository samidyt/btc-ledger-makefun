# STRATEGY.md — BTC Ledger bot

## The game

- Start: 1.0 BTC of paper money. Trade ETH, SOL and RAY against BTC on
  15-minute candles (288 steps, 3 days). One decision per candle line, in the
  order ETH, SOL, RAY. A buy/sell is 20–100% of total holdings, fills at the
  asset's next candle open, pays a 0.3% fee.
- Score: `final BTC × (1 − worst drawdown)`, computed from exact integers.
  At least one filled trade is required to take a prize; a bot that only
  holds scores exactly 1.0 and ranks below every bot that traded.
- Each entry runs twice; the two action logs must match byte for byte.

## What the practice data says

On the practice window (2026-12-01 → 2026-12-04) all three alts rose
7–10% against BTC with shallow drawdowns (ETH 1.8%, SOL 3.6%, RAY 4.7%),
while BTC itself fell ~11% in USD. The mean 15-minute move is 0.21–0.35%,
barely above the 0.3% fee — so a trade must capture a multi-candle move to
pay for itself. The house momentum baseline proves the point: it trades on
every single-candle direction change (440 trades) and scores 0.6209 BTC,
with a 21.2% drawdown. Churn loses; patience wins.

## The bot

A slow trend follower with hard exits. Per asset, fixed-point EMAs
(fast 4 candles, slow 16 candles, integer arithmetic, seeded at the first
close) plus an exact mirror of the replay engine's books (BTC balance,
quantities, pending fills, latest closes), so every decision uses the same
total holdings the engine will use.

- **Enter:** fast EMA ≥ slow EMA + 0.50%, after 8 candles of history.
  Buy 33% of total holdings. One entry per asset — no pyramiding, no
  averaging down.
- **Exit (whole position, first trigger wins):**
  - trailing stop: close 4.00% below the peak close since entry;
  - stop-loss: close 2.50% below the entry fill price;
  - strong-trend exit: fast EMA 1.00% below slow EMA (a real downtrend,
    not candle noise — a plain EMA cross was tested and churns).
- **Never trade on the last step** (the order could not fill).
- **Determinism:** integer math only, no randomness, no clock, no I/O
  besides stdin/stdout. Pending fills are inferred from the next line's
  timestamp exactly as the baseline does, including the no-candle rejection.

## Why not buy-and-hold?

Buy-and-hold-all scores 1.0544 on the practice window, slightly above this
bot's 1.0514. But the final window (2026-12-11 → 2026-12-14) is recorded
after entries close — its regime is unknown. A bot that cannot exit is
fully exposed if alts fall against BTC. The stops cost ~0.3% of practice
upside and buy ~9–10 points of score in a falling market.

## Regime stress tests

Practice-window parameters were frozen, then checked on three transforms
of the same candles (same engine, same bot):

| regime | this bot | buy-and-hold | house momentum |
|---|---|---|---|
| practice (alts up) | **1.0514** | 1.0544 | 0.6209 |
| mirrored (alts down) | **0.9211** | 0.8220 | — |
| time-reversed | **0.9201** | 0.8247 | — |
| block-shuffled returns | **1.0349** | 1.0583 | 0.9687 |
| **average** | **0.9819** | 0.9399 | — |
| **worst** | **0.9201** | 0.8220 | — |

(A "—" means not measured on that regime; the momentum baseline was only
run on the practice window, where it was already far behind.)

The chosen parameters sit on a flat optimum: neighbouring settings
(margin 30–70 bps, entry stop 1.5–3.5%, trailing stop 3.5–5%) all score
within ~0.01 of each other across regimes, so the bot is not tuned to a
knife-edge. A re-entry cooldown after stop-outs was tested and changed
nothing in any regime, so it was left out.

## Verification

- Exact engine mirror (a line-for-line port of the kit's `ledger.ts`
  scoring) driving the real `main.py` as a subprocess on the practice
  dataset: score 1.051400 BTC, final 1.072268 BTC, worst drawdown 1.946%,
  5 filled trades, no rejected orders. Identical on repeated runs.
- Kit grader (`grade-local --driver process`) could not run on this
  machine: it requires `python3.13` on PATH and only 3.12 is installed
  (no docker available). The bot uses stdlib-only code compatible with
  3.12 and 3.13, and the subprocess harness above reproduces the house
  engine exactly; the server-side grade is the remaining check.
