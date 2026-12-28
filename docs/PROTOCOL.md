# Evaluation protocol (frozen before the test half was opened)

- Unit: one 24-hour cycle, 12:00 UTC to the next daily option expiry. $10,000 capital, $10,000 inventory cap, $300 loss limit.
- Data: Delta India 1-minute perp candles and hourly mark prices of the actual expired option contracts.
- Volatility forecasts are walk-forward: each comes from a model trained only on earlier data.
- Cycles are split in time order. First half: development, 16 variant settings tried across two rounds (`research/sweep.py` and its git history). Second half: opened once, with the settings in this commit.
- Fills need price to trade through the level by a tick. Costs: 0.02% maker, 0.05% taker, 18% GST, 1 bp futures slippage, option fee, 1% option half-spread. Funding is not included (inventory averages near flat; stated as a limit).
- Success is judged on: days beyond the loss limit, breakout loss, and mean result against the basic grid. We report whatever comes out.
