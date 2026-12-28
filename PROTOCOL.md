# Experiment 01 · registered before fitting

Use India BTCUSD and ETHUSD one-minute bars for the 90 complete UTC days ending just before 28 December 2026. Use 60 days to fit, 15 for diagnostics, then one frozen 15-day test. Never train on a label crossing the boundary. Sample features after bar close, wait one full minute and enter at the following open. A decision sees only completed candles. Predict long and short gross barrier P&L separately. Stop first on ambiguous bars. Horizon 20 minutes, volatility-scaled barriers set at entry. Charge 5.9 bp each way and 2 bp round trip spread plus slippage, with a separate hypothetical closing waiver. Exclude trades crossing UTC eight-hour boundaries rather than assuming free funding.

Compare non-overlapping two-hour sessions including idle ones. Use identical stops, targets, timeouts, lot exposure (one unit of notional per trade in return space) and maximum four trades. Compare a momentum rule and random timing/direction. Report regimes ex post, never feed them to the model. Pair by day for uncertainty. No superiority claim without positive net returns and credible paired improvement. No tuning on the test. Reserve future observations for any revisions.

Live extensions such as user limits, intra-session adaptation, current quotes, invalidation, and manual stops require separate forward tests. A candle cannot prove a fill, its queue priority, or option liquidity.

After diagnostics, before test, add a random-side policy with the same model entry gate and exit engine to check whether lower turnover alone explains relative results. Its exit time can change the next eligible minute. Use 50 independent paths as for the original random policy. No changes to model or execution rules.
