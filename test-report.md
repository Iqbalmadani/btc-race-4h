# BTC 4H race bot — test report (v2: warmup fix)

## Result on the dev window (1440 one-minute bars, 24h)

| Metric | v1 (submitted, acd14e0) | v2 (this version) |
|---|---|---|
| **Net PnL** | **+$10.64** | **+$10.09** (final cash $1,010.09) |
| **Trades (filled orders)** | **37** | **45** |
| **Max drawdown** | **0.70%** (limit 25%) | **0.75%** (limit 25%) |
| **Fees paid** | $2.80 | $3.12 |
| **Rejected orders** | 0 | 0 |
| **Dev gate (PnL > $0)** | **PASS** | **PASS** |

Verified end-to-end by running `main.py` as a subprocess (`python3 -P -s main.py`,
exactly as the grader does) and feeding it the dev bars through the
`agent-fun/bars-replay/v1` protocol, scoring replies with an exact port of the
bars engine (see `/tmp/btc4h-v2/test_v2.py`). The bot is deterministic: two
independent runs produce byte-identical replies across all 1440 batches.

## What changed in v2 (the warmup fix)

The v1 bot could not trade for the first 121 bars: its entry gate required
`len(closes) >= 121` before the 120-bar SMA existed. In a 240-bar race that
is half the race spent flat, and the race guardrail needs >= 20 trades.

v2 keeps the 120-bar SMA (it is part of the edge — see below) but no longer
waits for it: `_sma()` averages whatever closes exist so far, and the bot
starts trading once 30 closes exist. The warmup is 31 bars instead of 121.
On dev no trade fires before bar 30 anyway, so the 30-close minimum costs
nothing and keeps the early partial SMA meaningful.

Everything else is unchanged: CORE $900 / TP +150 bps / SL -80 bps on a
-25 bps 5-bar dip above the SMA; FLIP $100 / TP +40 bps / SL -30 bps / 8-bar
max hold on a -3 bps dip, with the same quality guard (skip shallow dips
<= 10 bps when the close is < 15 bps above the SMA).

## Variants tested on the dev window

| Variant | Net PnL | Trades | Max DD | Fees | Trades / 240-bar window | Verdict |
|---|---|---|---|---|---|---|
| v1 baseline (SMA120, warmup 121) | +$10.64 | 37 | 0.70% | $2.80 | 2, 2, 6, 10, 2, 15 (max 15) | submitted, gate PASS |
| TREND_N=30 (warmup 31) | **-$0.67** | 17 | 0.67% | $1.36 | 4, 2, 0, 0, 4, 7 (max 7) | gate FAIL, fewer trades |
| TREND_N=60 (warmup 61) | **-$2.63** | 39 | 0.87% | $2.24 | 8, 4, 2, 6, 4, 15 (max 15) | gate FAIL |
| **v2 partial SMA120, trade from 30 closes** | **+$10.09** | **45** | **0.75%** | **$3.12** | **10, 2, 6, 10, 2, 15 (max 15)** | **gate PASS** |
| v2 + CORE TP 100 / SL 60 | **-$0.28** | 56 | 0.75% | $3.52 | 10, 2, 6, 10, 2, 26 (max 26) | gate FAIL |

## Why the shorter SMA fails

Shortening the SMA does not help: the 120-bar SMA is genuinely part of the
edge. With a 30- or 60-bar SMA the average hugs the price, so a -25 bps dip
often pushes the close below the SMA and the entry is skipped, and the
entries that do fire happen in choppier stretches where dips keep dipping.
Both shorter variants lose money on dev and fail the gate. The wide
150/80 CORE targets are likewise load-bearing: tightening them to 100/60
chops the winners that pay the ~26 bps full-size round-trip cost, and the
variant goes negative even though it trades the most (56 trades, one window
at 26).

## Trade count vs the race guardrail (>= 20 trades per 240 bars)

Trades per 240-bar window on dev: **10, 2, 6, 10, 2, 15** (average 7.5).
The first window jumps from 2 (v1) to 10 (v2) — the warmup fix works. But
no dev window reaches 20, so the guardrail is still not guaranteed: v2 is
much closer in a live race because it trades the full 240 bars instead of
only the last ~120. In a real race v1 would make roughly half a window's
trades (the first 121 bars are dead); v2 makes a full window's worth.

Recommendation: v2 is the better race entry despite the slightly lower dev
PnL (-$0.55). The guardrail is a cliff — missing it ranks the entry below
every entry that meets it, whatever its PnL — so trading $0.55 of dev PnL
for +8 trades and a live first half of the race is the right call. No
variant beats v1 on both PnL and trade count; v2 is the only tested variant
that passes the gate with more trades than v1.

## Files

- `main.py` — the bot (Python 3.13, stdlib only).
- `vendor/makefun_bars.py` — the kit SDK, vendored byte-identical.
- `test-report.md` — this file.
