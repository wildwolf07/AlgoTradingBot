# Keel: the grid bot that doesn't break

**Problem.** A grid earns small swings and loses on big moves. That is not bad luck, it is the shape of the trade. A grid's profit is exactly `lot / (2 x step) x (fills x step^2 - net move^2)`: it harvests movement and pays for the square of the trend. A stop-loss only locks that loss in.

**Idea.** Options are the one instrument that can cancel that second term. Keel buys a put below and a call above, sells nearer options to help pay for them, and sizes the whole book so its worst case at option expiry, at any price, fits the trader's limit. If the bot goes offline, the protection is already on the exchange.

## How it works
1. **Read:** Delta's live price, book, taker flow, open interest, option walls, put-call ratio, max pain and implied volatility.
2. **Decide:** a model forecasts the next day's volatility. That sets range and spacing, and prices each option by expected payoff against its real quote, which picks strikes and how much to sell.
3. **Protect, then trade:** options fill first. The grid is sized to the protection that actually filled.
4. **Adapt:** a changed forecast reshapes the grid. On a breakout it closes as much of the losing side as the limit allows, keeps the winning option, and starts a new grid at the new price.
5. **Report:** every action has a one-line reason, and the summary is net of fees.

## Where AI is used, and what it beats
A blend of ridge regression and gradient-boosted trees forecasts 24-hour volatility. Tested walk-forward on about 22 months, its error (QLIKE) is 42% lower than the trailing-24-hour rule on BTC and 44% lower on ETH. The gold result is similar but covers only four months. We could **not** show that this raises profit by itself.

## Results on data the strategy had not seen (2026)
$10,000 capital, $300 limit, one-day cycles, real option mark prices, after fees, spread and slippage.

| | BTC basic | BTC Keel | ETH basic | ETH Keel | Gold basic | Gold Keel |
|---|---|---|---|---|---|---|
| Average breakout day | -$205 | -$8 | -$271 | -$67 | -$72 | -$64 |
| Average day | -$18 | -$18 | -$32 | -$15 | -$7 | -$23 |
| Worst day | -$584 | -$278 | -$534 | -$282 | -$133 | -$162 |
| Days past the limit | 21 of 304 | 0 | 41 of 316 | 0 | 0 of 49 | 0 |

Every version lost money on average. Keel limits damage; it is not a profit machine. The smart grid **without** options lost less on an average day (BTC -$6, ETH -$4), because it trades smaller, but lost far more in BTC breakouts (-$90).

## What doesn't work yet
- For gold, options cost more than they saved. We suggest BTC or ETH.
- Funding is not in the backtest or the live profit figure.
- Taker flow, open interest walls, put-call ratio and max pain are shown to the trader but do not move the grid. We have no history to test them on.
- Option fills in the backtest assume mark price plus or minus 1%. Demo quotes are often wider.
- Sessions under 6 hours use tighter spacing so there is something to watch. That mode is not backtested, and our tests of tight grids lost money to fees.
- A session does not survive a server restart; its options stay on the exchange.
