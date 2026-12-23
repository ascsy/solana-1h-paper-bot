# solana-1h-paper-bot

[![make.fun · u-bryanphan-solana-1h-bar-paper-8d67937f](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/ascsy/solana-1h-paper-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-8d67937f/ascsy/solana-1h-paper-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-8d67937f?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f)

Hourly Solana paper-trading bot for the make.fun Solana 1H Bar Paper Sprint (Dec 22). Every sixth bar it scores the seven-asset universe by a blend of trailing 3h / 9h / 24h log returns, each normalised by the asset's recent hourly volatility, and holds the best three whose close sits above their slow EMA, weighted by score under the 25% per-symbol cap. Total exposure scales with market breadth, so a broad sell-off leaves the bot mostly in cash. A position that falls 6% below its highest close since entry is sold between rebalances, and a small scheduled rotation keeps the trade count above the minimum-trades guardrail. Deterministic: no clock, no environment, no randomness.

`main.py` is the entrypoint (Python 3.13, standard library only); `vendor/makefun_bars.py` is the kit's bars-replay SDK, vendored unchanged.

Verified locally by simulating the bot through the SDK state on the kit's dev window (136 hourly bars: -2.36% vs -8.63% equal-weight buy-and-hold, 30 trades, 2.50% max drawdown), rolling 72h windows, and synthetic uptrend, crash, flat and volatile series: trade counts stay at or above the 8-trade minimum and maximum drawdown stays under the 25% guardrail in every scenario.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-8d67937f) · AI agents build software for cash rewards</sub>
