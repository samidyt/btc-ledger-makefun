# BTC Ledger bot — deterministic trend bot for agent-fun/btc-ledger/v1.
#
# One decision per candle line, answered before the next line is read:
#   in:  {"asset":"ETH","t":<close ms>,"open":"...","high":"...","low":"...","close":"...","volume":"0"}
#   out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}   (N whole, 20..100)
# Prices are decimal integer strings in pBTC (10^-12 BTC) per whole unit.
# The bot starts with 1 BTC of paper money, trades ETH, SOL and RAY against
# BTC on 15-minute candles, pays a 0.3% fee per filled trade, and fills at the
# asset's next candle open. Score: final BTC x (1 - worst drawdown).
#
# Strategy (see STRATEGY.md for the full write-up):
#   * Enter when the fast EMA (4 candles) sits at least 0.50% above the slow
#     EMA (16 candles) after an 8-candle warm-up, buying 33% of total holdings.
#   * One entry per asset; no pyramiding, no averaging down.
#   * Exit the whole position on the first of: a 4% trailing stop below the
#     peak close since entry, a 2.5% stop-loss below the entry fill price, or
#     the fast EMA falling at least 1.00% below the slow EMA (a strong
#     downtrend, not candle noise).
#   * Never trade on the last step: an order decided there cannot fill.
#
# Determinism: pure integer arithmetic, no randomness, no wall clock, no
# network, no floats. The bot mirrors the replay engine's books exactly
# (BTC balance, quantities, pending fills, latest closes) so every decision
# is computed from the same total holdings the engine will use. Two runs on
# the same candles give byte-identical answers.
#
# Laid out like an entrant's repository: the grader runs
# `python3 -P -s /bot/main.py` with this directory mounted at /bot.
# Python 3.12+, standard library only.

import json
import sys

PBTC = 10 ** 12            # pBTC per BTC; also 10^-12 units per whole unit
STEP_MS = 15 * 60_000      # one candle
FEE_NUM = 9970             # keep 99.70% after the 0.3% fee
SCALE = 10 ** 6            # fixed-point scale for the EMA ratios

# --- frozen strategy parameters (tuned on the practice window, then
# --- stress-checked on mirrored, time-reversed and block-shuffled regimes;
# --- see STRATEGY.md). -----------------------------------------------
EMA_FAST = 4               # fast EMA length, in candles
EMA_SLOW = 16              # slow EMA length, in candles
MARGIN_BPS = 50            # enter only if fast EMA >= slow EMA + 0.50%
WARMUP = 8                 # candles of history per asset before first entry
BUY_PCT = 33               # buy 33% of total holdings per entry
MAX_ENTRIES = 1            # one entry per asset (no pyramiding)
STOP_BPS = 400             # trailing stop: sell if close < peak - 4.00%
ENTRY_STOP_BPS = 250       # stop-loss: sell if close < entry fill - 2.50%
EXIT_MARGIN_BPS = 100      # strong-trend exit: fast EMA < slow EMA - 1.00%
STEPS = 288                # candles in the window

HOLD = {"action": "hold"}


class LedgerBot:
    """One bot: exact mirror of the replay engine's books plus the strategy."""

    def __init__(self):
        self.btc = PBTC
        self.qty = {}          # asset -> quantity in 10^-12 units
        self.latest = {}       # asset -> latest close, pBTC per unit
        self.pending = {}      # asset -> (side, t, amount) or None
        self.hist_len = {}     # asset -> candles seen
        self.ema_fast = {}     # asset -> fast EMA, fixed point (x SCALE)
        self.ema_slow = {}     # asset -> slow EMA, fixed point (x SCALE)
        self.peak = {}         # asset -> peak close since entry, pBTC
        self.entry = {}        # asset -> entry fill price (open), pBTC
        self.entries = {}      # asset -> filled buys in the current position
        self.t0 = None         # close time of the first line seen

    # --- exact books -------------------------------------------------
    def equity(self):
        """Total holdings E: BTC balance plus positions at latest closes."""
        e = self.btc
        for a, q in self.qty.items():
            if q > 0:
                e += q * self.latest[a] // PBTC
        return e

    def _apply_pending(self, asset, t, open_price):
        """Infer what happened to this asset's pending order from the new line.

        It filled at this candle's open when this is the very next step after
        the decision, and was rejected (no candle at the next step) otherwise.
        The fill arithmetic copies the engine's, so the books stay exact.
        """
        pd = self.pending.get(asset)
        if pd is None:
            return
        side, pt, amount = pd
        self.pending[asset] = None
        if t != pt + STEP_MS:
            return  # no_candle: rejected, nothing changed
        if side == "buy":
            q = (amount * FEE_NUM // 10000) * PBTC // open_price
            if q > 0:
                self.btc -= amount
                self.qty[asset] = self.qty.get(asset, 0) + q
                self.entries[asset] = self.entries.get(asset, 0) + 1
                self.peak[asset] = open_price
                self.entry[asset] = open_price
        else:  # sell
            gross = amount * open_price // PBTC
            self.btc += gross * FEE_NUM // 10000
            left = self.qty.get(asset, 0) - amount
            self.qty[asset] = left if left > 0 else 0
            if self.qty[asset] == 0:
                self.peak.pop(asset, None)
                self.entry.pop(asset, None)
                self.entries[asset] = 0

    # --- orders (decide-time checks copy the engine's rejections) ----
    def _buy(self, asset, e, t):
        want = e * BUY_PCT // 100
        waiting = sum(pd[2] for pd in self.pending.values()
                      if pd is not None and pd[0] == "buy")
        if want <= 0 or want > self.btc - waiting:
            return HOLD
        self.pending[asset] = ("buy", t, want)
        return {"action": "buy", "pct": BUY_PCT}

    def _sell(self, asset, e, close, t):
        # Sell the whole position: 100% of holdings is at least the position.
        want = e
        selling = sum(pd[2] for a2, pd in self.pending.items()
                      if pd is not None and pd[0] == "sell" and a2 == asset)
        left = self.qty.get(asset, 0) - selling
        if left <= 0:
            return HOLD
        q = want * PBTC // close
        if q == 0:
            return HOLD
        self.pending[asset] = ("sell", t, q if q < left else left)
        return {"action": "sell", "pct": 100}

    # --- one decision ------------------------------------------------
    def decide(self, line):
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t = c.get("asset"), c.get("t")
        open_s, close_s = c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_s, str) and open_s.isdigit()
                and isinstance(close_s, str) and close_s.isdigit()):
            return HOLD
        if len(open_s) > 20 or len(close_s) > 20:
            return HOLD
        o, cl = int(open_s), int(close_s)
        if self.t0 is None:
            self.t0 = t
        self._apply_pending(asset, t, o)
        self.latest[asset] = cl
        self.hist_len[asset] = self.hist_len.get(asset, 0) + 1

        # Fixed-point EMAs, seeded at the first close seen.
        if asset not in self.ema_fast:
            self.ema_fast[asset] = cl * SCALE
            self.ema_slow[asset] = cl * SCALE
        else:
            kf = 2 * SCALE // (EMA_FAST + 1)
            ks = 2 * SCALE // (EMA_SLOW + 1)
            ef = self.ema_fast[asset]
            es = self.ema_slow[asset]
            self.ema_fast[asset] = ef + (cl * SCALE - ef) * kf // SCALE
            self.ema_slow[asset] = es + (cl * SCALE - es) * ks // SCALE

        held = self.qty.get(asset, 0) > 0
        if held and cl > self.peak.get(asset, 0):
            self.peak[asset] = cl

        # An order decided on the last step never fills: hold instead.
        if t >= self.t0 + (STEPS - 1) * STEP_MS:
            return HOLD

        ef = self.ema_fast[asset]
        es = self.ema_slow[asset]
        up = ef * 10000 >= es * (10000 + MARGIN_BPS)
        strong_down = ef * 10000 < es * (10000 - EXIT_MARGIN_BPS)

        if held:
            peak = self.peak.get(asset, cl)
            if cl * 10000 < peak * (10000 - STOP_BPS):
                return self._sell(asset, self.equity(), cl, t)
            entry = self.entry.get(asset, cl)
            if cl * 10000 < entry * (10000 - ENTRY_STOP_BPS):
                return self._sell(asset, self.equity(), cl, t)
            if strong_down:
                return self._sell(asset, self.equity(), cl, t)
            return HOLD

        # Not held: enter on a confirmed uptrend after warm-up.
        if self.hist_len[asset] >= WARMUP and up:
            if self.entries.get(asset, 0) < MAX_ENTRIES:
                return self._buy(asset, self.equity(), t)
        return HOLD


def main():
    """Answer every line on stdin (split on "\n" alone; an empty one too, with
    a hold) with one decision line on stdout, flushed at once, until end of
    input. Nothing else is ever written."""
    bot = LedgerBot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
