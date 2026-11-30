"""BTC 4h race bot for make.fun (btc-race-4h-20261129-1500).

Long-only scalper on CBBTC (cbBTC), 1-minute bars, $1,000 USDC capital.
Two sleeves, one position at a time (max_open_positions = 1):

  CORE  - the profit engine. Buys a real dip (5-bar return <= -25 bps)
          while price sits above its 120-bar SMA, size $900, and holds for a
          big move: take profit +150 bps, stop loss -80 bps. The SMA is
          partial until 120 closes exist (it averages whatever closes are
          available), and the bot starts trading once 30 closes exist —
          waiting for the full 120 bars would waste half of a 240-bar race.
  FLIP  - the trade-count sleeve. Buys a small dip (5-bar return <= -3 bps)
          in the same uptrend, size $100 (the minimum notional), and exits
          fast: take profit +40 bps, stop loss -30 bps, or after 8 bars.
          A quality guard skips the dust trades: a shallow dip (<= 10 bps)
          in a weak uptrend (close < 15 bps above the 120-bar SMA) is noise,
          not a setup, so the bot stays flat. Flips lose a little on their
          own (-$4.31 on dev, vs -$6.77 before the guard); they exist to
          keep the bot trading regularly (the race needs >= 20 trades per
          240 bars) while the core waits for a genuine dip.

Why this shape: the dev window is a noisy, slightly up-trending market
(+1.04% over 24h, ~0.057% per-minute volatility). A round trip costs ~12 bps
(4 bps fee + 2 bps slippage each way), so frequent full-size trading bleeds
fees faster than the drift pays. Every active strategy I tested (EMA cross,
RSI-Bollinger, momentum, Donchian, trailing stops) lost money on the dev
window; only buy-and-hold (+$6.39) and this dip-buying core (+$14.54 at full
size) cleared the gate. The core rides the drift by buying dips and holding
for a wide target; the flips add trade count at small size so they cannot
sink the core.

All arithmetic is exact integer math (basis points). No randomness, no clock,
no network, no files: the same input always produces the same orders.
Python 3.13, standard library only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars  # noqa: E402

SYMBOL = "CBBTC"
USDC = 1_000_000
BPS = 10_000

# --- strategy parameters (tuned on the 1440-bar dev window) ---
TREND_N = 120          # SMA length for the uptrend filter
RWIN = 5               # dip measured over this many bars
CORE_SIZE = 900 * USDC  # core buy size ($900)
CORE_DIP_BPS = 25       # core entry: 5-bar return <= -25 bps
CORE_TP_BPS = 150       # core take profit
CORE_SL_BPS = 80        # core stop loss
FLIP_SIZE = 100 * USDC  # flip buy size ($100, the minimum notional)
FLIP_DIP_BPS = 3        # flip entry: 5-bar return <= -3 bps
FLIP_TP_BPS = 40        # flip take profit
FLIP_SL_BPS = 30        # flip stop loss
FLIP_MAX_HOLD = 8       # flip forced exit after this many bars
FLIP_SHALLOW_BPS = 10   # flip guard: a dip this shallow is noise unless the trend is strong
FLIP_MIN_TREND_BPS = 15 # flip guard: skip shallow dips when close is < 15 bps above the SMA
MAX_SLIP_BPS = 100      # max slippage the engine may accept (1%)


class Bot:
    """Holds the running state: close history and which sleeve is open."""

    def __init__(self):
        self.closes = []        # CBBTC closes, one per batch, oldest first
        self.is_flip = False    # True while the open position is a flip
        self.flip_age = 0       # bars since the flip was opened

    def on_batch(self, state, batch):
        if state.warming_up:
            return []
        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)
        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if qty <= 0:
            # Flat: the position flag is meaningless without a position.
            self.is_flip = False
            self.flip_age = 0

        if qty > 0:
            return self._exit(state, holding, close)

        # Flat: look for an entry. The trend filter uses the 120-bar SMA,
        # but it does not wait for 120 bars: _sma() averages whatever closes
        # exist so far, so the bot can trade once 30 closes exist instead of
        # sitting out the first 121 bars (half of a 240-bar race). Thirty
        # closes is enough for the partial SMA to be meaningful while still
        # leaving the whole race tradable.
        if len(self.closes) < 30:
            return []
        sma = self._sma()
        if close <= sma:
            return []  # no uptrend, stay flat
        ref = self.closes[-RWIN - 1]
        if close * BPS <= ref * (BPS - CORE_DIP_BPS):
            amount = min(CORE_SIZE, state.cash)
            if amount >= 100 * USDC:
                self.is_flip = False
                self.flip_age = 0
                return [self._buy(amount)]
        if close * BPS <= ref * (BPS - FLIP_DIP_BPS):
            # FLIP quality guard: skip the dust trades. A flip only earns its
            # ~12 bps round-trip cost when the dip is real or the trend is
            # strong; a shallow dip (<= 10 bps) in a weak uptrend (close
            # < 15 bps above the SMA) is noise, not a setup, so stay flat.
            dip_bps = (ref - close) * BPS // ref
            spread_bps = (close - sma) * BPS // sma
            if dip_bps <= FLIP_SHALLOW_BPS and spread_bps < FLIP_MIN_TREND_BPS:
                return []
            amount = min(FLIP_SIZE, state.cash)
            if amount >= 100 * USDC:
                self.is_flip = True
                self.flip_age = 0
                return [self._buy(amount)]
        return []

    def _exit(self, state, holding, close):
        """Decide whether to close the open position this bar."""
        value = state.value(SYMBOL, holding.qty)
        cost = holding.cost
        if self.is_flip:
            self.flip_age += 1
            if (value * BPS >= cost * (BPS + FLIP_TP_BPS)
                    or value * BPS <= cost * (BPS - FLIP_SL_BPS)
                    or self.flip_age >= FLIP_MAX_HOLD):
                return [self._sell(holding.qty)]
            return []
        if (value * BPS >= cost * (BPS + CORE_TP_BPS)
                or value * BPS <= cost * (BPS - CORE_SL_BPS)):
            return [self._sell(holding.qty)]
        return []

    def _sma(self):
        window = self.closes[-TREND_N:]
        return sum(window) // len(window)

    @staticmethod
    def _buy(notional):
        return {"side": "buy", "symbol": SYMBOL,
                "notional_quote_units": int(notional),
                "max_slippage_bps": MAX_SLIP_BPS}

    @staticmethod
    def _sell(qty):
        return {"side": "sell", "symbol": SYMBOL, "qty": int(qty),
                "max_slippage_bps": MAX_SLIP_BPS}


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
