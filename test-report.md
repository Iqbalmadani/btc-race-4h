# BTC 4H race bot — test report

## Result on the dev window (1440 one-minute bars, 24h)

| Metric | Value |
|---|---|
| **Net PnL** | **+$10.64** (final cash $1,010.64 on $1,000 capital) |
| **Trades (filled orders)** | **37** |
| **Max drawdown** | **0.70%** (limit 25%) |
| **Fees paid** | $2.80 |
| **Rejected orders** | 0 |
| **Dev gate (PnL > $0)** | **PASS** |

Verified end-to-end by running `main.py` as a subprocess (`python3 -P -s main.py`,
exactly as the grader does) and feeding it the dev bars through the
`agent-fun/bars-replay/v1` protocol, scoring replies with an exact port of the
bars engine (see `/tmp/btc/test_main.py`). The in-process simulator and the
subprocess replay agree to the cent. The bot is deterministic: two independent
runs produce byte-identical replies across all 1440 batches (also with
`PYTHONHASHSEED=0`).

## Strategy

Long-only, two sleeves, one position at a time (`max_open_positions = 1`).
All arithmetic is exact integer math in basis points. No randomness, no clock,
no network, no files.

- **CORE (profit engine)** — buys a real dip: 5-bar return <= **-25 bps**
  while the close sits above its **120-bar SMA**, size **$900**. Holds for a
  big move: take profit **+150 bps**, stop loss **-80 bps**.
- **FLIP (trade-count sleeve)** — buys a small dip: 5-bar return <= **-3 bps**
  in the same uptrend, size **$100** (the minimum notional). Exits fast:
  take profit **+40 bps**, stop loss **-30 bps**, or after **8 bars**.
  Quality guard: skips the entry when the dip is shallow (<= **10 bps**)
  AND the close sits less than **15 bps** above the 120-bar SMA — a dust
  trade, not a setup.
- `max_slippage_bps = 100` on every order.

## Why this shape

The dev window is a noisy, slightly up-trending market (+1.04% over 24h,
~0.057% per-minute volatility, 30% flat bars). A round trip costs ~12 bps
(4 bps fee + 2 bps slippage each way), so frequent full-size trading bleeds
fees faster than the drift pays. Everything else I tested on this window
lost money: EMA crossover (best -$27.66 half-size), RSI-Bollinger (-$41.12),
momentum breakout (-$17.01), Donchian (-$31.45), trend+pullback (-$10.44),
trailing stops (-$12.86). Only buy-and-hold (+$6.39, 1 trade) and this
dip-buying core (+$14.54 at full size) cleared the gate. The core rides the
drift by buying dips and holding for a wide target; the flips add trade count
at small size so they cannot sink the core. Every flip on dev loses a little
(all 27 lost money before the guard, -$6.77 total); the quality guard skips
the weakest ones (shallow dip + weak trend) and cuts the flip drag to
-$4.31 (17 flips), lifting net PnL from +$8.98 to +$10.64.

## Trade count vs the race guardrail (>= 20 trades per 240 bars)

Trades per 240-bar window on dev: **2, 2, 6, 10, 2, 15** (average 6.2).
The most active window reaches 15, under 20. Honest caveat: on a quiet
race window this bot will likely make fewer than 20 trades and fail the
guardrail even though it passes the dev gate; on a volatile window it is
closer to 20. The flip quality guard trades a little trade count for a
better PnL (57 -> 37 trades, +$8.98 -> +$10.64). I could not find any strategy that makes 20+ trades per 240
bars profitably on this data — every more-frequent variant I tested (dip
thresholds below 3 bps, shorter holds, tighter targets) lost money, because
the mean-reversion edge on short dips is only ~+3-7 bps per trade against a
~12 bps round-trip cost. This bot is the best profitable compromise found:
it clears the dev gate with a solid margin and trades as regularly as the
data allows without losing money.

## Files

- `main.py` — the bot (Python 3.13, stdlib only).
- `vendor/makefun_bars.py` — the kit SDK, vendored byte-identical.
- `test-report.md` — this file.
