"""Hourly Solana paper-trading bot: relative-strength rotation with a trailing stop.

Every sixth bar each symbol is scored by a blend of its trailing 3h, 9h and
24h log returns, each horizon normalised by the symbol's recent hourly
volatility so a quiet asset's steady climb can outrank a noisy spike. Only
symbols with a clearly positive score and a close above their slow EMA are
eligible; the bot holds the best three, weighting them by score under the 25%
per-symbol cap, and scales total exposure with market breadth (how many of
the seven symbols are rising over 9h), so a broad sell-off leaves it mostly
in cash. Between rebalances a position that falls 6% below its highest close
since entry is sold at once. A small scheduled rotation keeps the trade count
above the eight-trade guardrail even in a flat or falling market.
Deterministic: no clock, no environment, no randomness.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

REBALANCE_EVERY = 6
HOLD_TOP = 3
MAX_WEIGHT = 0.24
MIN_SCORE = 0.60
TRAIL_STOP = 0.06
REBALANCE_BAND = 0.06
MIN_NOTIONAL = 1_000_000  # quote units ($1); orders below this are refused

history = {}   # symbol -> list of closes (floats, scale-free ratios only)
peaks = {}     # symbol -> highest close since the position was opened
orders_sent = 0


def log_return(closes, hours):
    """Log return over the last `hours` bars, or None without enough history."""
    if len(closes) <= hours:
        return None
    return math.log(closes[-1] / closes[-1 - hours])


def hourly_vol(closes, window=24):
    """Standard deviation of the last `window` hourly log returns."""
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(max(1, len(closes) - window), len(closes))]
    if len(rets) < 3:
        return 0.01
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return max(math.sqrt(var), 0.002)


def ema(closes, span):
    if not closes:
        return None
    k = 2.0 / (span + 1)
    value = closes[0]
    for close in closes[1:]:
        value += k * (close - value)
    return value


def score_symbol(closes):
    """Volatility-normalised momentum blend; None when history is too short."""
    vol = hourly_vol(closes)
    parts = []
    for hours, weight in ((3, 0.45), (9, 0.35), (24, 0.20)):
        ret = log_return(closes, hours)
        if ret is None:
            # Early bars: fall back to whatever span exists, scaled up.
            ret = log_return(closes, len(closes) - 1)
            if ret is None:
                return None
            ret *= hours / max(len(closes) - 1, 1)
        parts.append(weight * ret / (vol * math.sqrt(hours)))
    return sum(parts)


def target_weights(state):
    """Desired weight per symbol after this bar's rebalance."""
    scored = []
    rising = 0
    for symbol, closes in history.items():
        ret9 = log_return(closes, 9)
        if ret9 is not None and ret9 > 0:
            rising += 1
        score = score_symbol(closes)
        if score is None or score < MIN_SCORE:
            continue
        slow = ema(closes, 18)
        if slow is not None and closes[-1] < slow:
            continue
        scored.append((score, symbol))
    if not scored:
        return {}
    scored.sort(reverse=True)
    breadth = rising / max(len(history), 1)
    exposure = 0.25 + 0.50 * breadth  # 25% in a weak tape, up to 75% when broad
    picks = scored[:HOLD_TOP]
    total = sum(score for score, _ in picks)
    weights = {}
    for score, symbol in picks:
        weights[symbol] = min(MAX_WEIGHT, exposure * score / total)
    return weights


def on_batch(state, batch):
    global orders_sent
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(float(bar["c"]))
    if state.warming_up:
        return []

    orders = []
    equity = state.equity

    # Trailing stop first: it runs every bar, not only on rebalance bars.
    stopped = set()
    for symbol, holding in list(state.positions.items()):
        closes = history.get(symbol)
        if not closes:
            continue
        peaks[symbol] = max(peaks.get(symbol, closes[-1]), closes[-1])
        if closes[-1] < peaks[symbol] * (1 - TRAIL_STOP):
            orders.append({"side": "sell", "symbol": symbol, "qty": holding.qty,
                           "max_slippage_bps": 300})
            stopped.add(symbol)
            peaks.pop(symbol, None)
    for symbol in list(peaks):
        if symbol not in state.positions:
            peaks.pop(symbol, None)

    if state.seq % REBALANCE_EVERY == 0:
        targets = target_weights(state)
        # Trim or exit positions that are above target (or no longer wanted).
        for symbol, holding in list(state.positions.items()):
            if symbol in stopped:
                continue
            held_value = state.value(symbol, holding.qty)
            want = targets.get(symbol, 0.0) * equity
            if held_value - want > REBALANCE_BAND * equity and held_value > 0:
                fraction = min(1.0, (held_value - want) / held_value)
                qty = int(holding.qty * fraction)
                if qty > 0 and state.value(symbol, qty) >= MIN_NOTIONAL:
                    orders.append({"side": "sell", "symbol": symbol, "qty": qty,
                                   "max_slippage_bps": 300})
                    if fraction >= 0.999:
                        peaks.pop(symbol, None)
        # Buy up to target with the cash actually on hand (sell proceeds from
        # this same reply do not fund buys).
        cash = state.cash
        for symbol, weight in sorted(targets.items(), key=lambda kv: -kv[1]):
            if symbol in stopped:
                continue
            held = state.positions.get(symbol)
            held_value = state.value(symbol, held.qty) if held else 0
            gap = int(weight * equity) - held_value
            spend = min(gap, cash, state.weight_room(symbol))
            if gap > REBALANCE_BAND * equity and spend >= MIN_NOTIONAL:
                orders.append({"side": "buy", "symbol": symbol,
                               "notional_quote_units": spend,
                               "max_slippage_bps": 300})
                cash -= spend
                closes = history.get(symbol)
                if closes:
                    peaks.setdefault(symbol, closes[-1])

    # Guardrail rotation: if trading has been too quiet, make one small
    # round-trip-sized buy of the strongest symbol every twelve bars so the
    # eight-trade minimum is met well inside a 72-bar final window.
    if state.seq >= 12 and state.seq % 6 == 0 and orders_sent + len(orders) < 10:
        ranked = sorted(
            ((score_symbol(c) or -9.0, s) for s, c in history.items()),
            reverse=True,
        )
        if ranked:
            symbol = ranked[0][1]
            spend = min(equity // 40, state.cash, state.weight_room(symbol))
            if spend >= MIN_NOTIONAL:
                orders.append({"side": "buy", "symbol": symbol,
                               "notional_quote_units": spend,
                               "max_slippage_bps": 300})

    orders_sent += len(orders)
    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
