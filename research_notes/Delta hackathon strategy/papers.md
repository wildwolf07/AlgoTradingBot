# Smart scalper research and tests

## What is predictable on a tradable horizon?

### Takeaway
Use a minute-scale model for setup selection and a separate short-lived execution signal. Prove their contributions separately. There is no evidence here that one tick of directional predictability pays for two executions on Delta.

### Cited Findings
- Cont, Kukanov and Stoikov relate contemporaneous midprice changes in 50 US equities to net changes at the touch, with more impact per unit in thin markets. Quote changes include liquidity provision and cancellation. See especially equations 1–4 and the 10-second regressions in [The Price Impact of Order Book Events](https://arxiv.org/pdf/1011.6402).
- Gould and Bonart fit logistic regressions of the next midprice direction against bid/ask queue imbalance in ten Nasdaq stocks. Performance varies with tick size. See figures 4–5 and the out-of-sample comparison in [Queue Imbalance as a One-Tick-Ahead Price Predictor](https://arxiv.org/pdf/1512.03492).
- Albers et al. study 500 ms Bitcoin returns across venues. Fee regimes materially affect whether forecast quality yields exploitable returns. Their horizon and venues differ from a retail Delta API session. See [Fragmentation, Price Formation, and Cross-Impact in Bitcoin Markets](https://arxiv.org/pdf/2108.09750), especially pp. 22–23 and 39–41.
- Live Binance Bitcoin experiments show a negative association between maker fill probability and post-fill returns. Joining a long queue on a favorable signal can select precisely the adverse cases when the queue disappears. The authors also study reversal prediction and simplify latency. See [The Market Maker’s Dilemma](https://arxiv.org/pdf/2502.18625), §§3, 7.

### Inferences
- For bid and ask prices b,a with quantities B,A, prime denoting previous update, accumulate event pressure
  `e = 1[b≥b′]B − 1[b≤b′]B′ − 1[a≤a′]A + 1[a≥a′]A′`.
  Normalize the trailing sum by mean top-level depth. Snapshot polling aliases events, so label that feature a proxy. Reset on missing sequence numbers. Static imbalance `I=(B−A)/(B+A)` and the weighted quote `(aB+bA)/(B+A) = mid + spread·I/2` are algebraically related. Avoid counting them as independent votes.
- Build causal candidates for pullbacks, breakouts and bounces using *previous* rolling extrema, normalized drift, realized volatility, relative volume and distance to a moving anchor. Use signed return and signed flow relative to intended direction. Compare a regularized classifier against unconditional style frequencies. Collect depth updates with local arrival times. Until sufficient aligned observations exist, keep depth out of the historical classifier and use quotes for execution cost only.
- Label first exit after feasible entry using the actual stop, target, trailing and timeout logic. Fit a penalized multinomial model of stop, target and other exit, or fit expected net return directly. Train on all causally eligible simulated attempts with the same execution policy, separately tracking fill likelihood. Re-estimate on a rolling schedule only after labels mature. For a session adjustment, shrink the mean prediction error within a setup toward zero via `sum(realized − forecast)/(κ+n)`. Select κ in training, bound influence and update only after a close. Changes may affect ranking within user limits, never increase size to recover. Compare against a frozen model.
- Monitor post-fill signed midpoint drift at 1, 5 and 30 seconds alongside quote age, queue estimate and fill rate. Use a separately tested time-to-live and cancel/reconcile before repricing. A touch alone is insufficient evidence of a passive fill. If historical depth is absent, show separate taker and conservative trade-through scenarios. Candle-only replay cannot substantiate queue priority or real maker fill rates.

### Gaps
- No cited study demonstrates net alpha on Delta. The decay curve versus measured round-trip latency, queue behavior, stale quotes and spread differences between demo and production remain empirical questions.

## How should the offer affect execution?

### Takeaway
Treat the waiver as an expiring reduction in exit cost. Show the tradeoff to the trader in cash and basis points, keeping simulated and actual fees separate.

### Cited Findings
- [Official challenge, PS2](https://docs.google.com/document/d/1zUgTmlpIxV4c0KYIwr68IvQbmrRVRJzjmQI4A3JtS_0/edit) requires an offer comparison, option switching, adaptive session behavior, exchange stops and completed demo trades.
- [Delta’s Futures Scalper Offer](https://www.delta.exchange/support/solutions?articleId=80001149608) requires opt-in in advance, lists excluded products and accounts and illustrates maker and taker fees excluding GST. [Delta’s separate promotional terms](https://www.delta.exchange/support/solutions?articleId=80001172745&categoryId=80000464980&folderId=80000723382) list 30 minutes for BTCUSD and ETHUSD and 15 for other eligible futures, distinguish vouchers from cash and exclude options. [India fees](https://www.delta.exchange/fees) specify GST on fees.

### Inferences
- For each entry route, compare expected cash value `Σ_q P(filled quantity=q | x,route) × E[net P&L | x,route,q]`, including zero fills and any fallback path. In the binary full-fill case with gross gain G, gross loss L and constant total friction C, `p_BE=(L+C)/(G+L)`. A 20 bp target, 10 bp stop, 5 bp entry and 2 bp combined crossing/slippage require 56.7% wins with free close and 73.3% with another 5 bp closing fee, illustrative before tax and funding. With 18% GST on those fees the rates become 59.7% and 79.3%. If C≥G the trade has no positive expected value in this model. Timeouts and unequal quantities require the full expectation.
- At each protected position, evaluate hold relative to immediate liquidation. With signed direction d, underlying units Q, achievable closing VWAP P, remaining fees F and net funding cost K, the incremental value is `dQ·E[P_future−P_now] − E[F_future−F_now + K] − risk_buffer`. The entry fee cancels. Compare before the deadline less a measured high percentile of exit latency and clock uncertainty. Use earliest open fill for a conservative timer. A session end, invalidation, risk limit or stop overrides this choice. Estimate using only paths that survived until the decision. A forecast from entry is stale here.
- For an option switch, compare executable premium at the ask against scenario-weighted future bids less fees, assuming IV stress, time decay and a common risk budget. At expiry a call uses max(S−strike,0), a put max(strike−S,0). Do not reuse terminal payoff as an intraday quote. Favor long premium for bounded premium exposure. Check stop support, exit liquidity, lot size and session end first. Flatten and reconcile futures before switching.
- For actual fills, compute realized P&L using volume-weighted fills and contract multipliers. Show slippage versus decision mid as attribution only, since subtracting it again double-counts it. Keep a second ledger with the same fills and hypothetical standard fees and a third with hypothetical eligible fees. Separately rerun policies with the waiver disabled to measure changed behavior. Keep unverified offers out of hard loss budgets.

### Gaps
- Demo fee treatment, account eligibility, fill matching across lot ages and exact cutoff equality require verification. Stops can slip through gaps. Reject unsafe planned risk and report realized breaches separately.

## What would establish an advantage over luck?

### Takeaway
The unit of comparison is a complete paired session. Report uncertain or negative results, including days on which no opportunities qualified.

### Cited Findings
- [White, A Reality Check for Data Snooping](https://doi.org/10.1111/1468-0262.00152) tests superiority over a benchmark while accounting for selection across a specification search.
- [Bailey, Borwein, López de Prado and Zhu, The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf) examine how often an in-sample winner falls below the median out of sample using combinatorially symmetric splits. This is a diagnostic for a collection of strategies.
- [Official challenge, PS2](https://docs.google.com/document/d/1zUgTmlpIxV4c0KYIwr68IvQbmrRVRJzjmQI4A3JtS_0/edit) requests trending, sideways and volatile sessions, random entries with matched stops and targets, achieved and break-even win rates and an AI comparison against fixed rules.

### Inferences
- Predeclare instruments, horizons, risk limits, costs and candidate variants. Use chronological expanding training, later calibration, then untouched testing. Purge any training example whose exit could reach evaluation. Fit normalizers and thresholds exclusively on training data. Label volatile sessions first using realized volatility above the training 80th percentile, then classify remaining sessions via efficiency `|Σr|/Σ|r|` above the training median as trending, otherwise sideways. Use these ex-post labels for reporting only. Treat a zero denominator as sideways. Include all sessions chronologically.
- Replay (1) random eligible times with direction constrained by the user and attempt rate estimated in training over at least 200 fixed seeds, (2) fixed style triggers, (3) frozen trained selector, (4) adaptive selector. Keep sizing, risk gates, target and stop functions, duration, latency and fill logic identical. Add a matched-count diagnostic if activity differs. For bars touching both barriers use stop-first and flag ambiguity. Enter no earlier than the next executable observation.
- Compute each session’s net difference to mean random and to fixed on identical data. Bootstrap contiguous blocks of days, preserving dependence across symbols and strategies. Report intervals and day counts. Seed dispersion measures random-policy variation, not uncertainty about future market days. If selecting among many models on the same interval, retain the entire trial ledger and test the maximum centered performance differential with common block resamples or obtain fresh data. Avoid claims based on a single chosen equity curve.
- Report net mean, median, worst session, intraday drawdown marked at executable prices, attempt and completion counts, fill and partial-fill denominators, offer participation and model calibration. For empirical closed outcomes let W and D be mean net positive result and absolute mean net negative result. Compare observed nonflat win rate to `D/(W+D)`, report flats separately, and show unavailable when either class is missing. This is a descriptive decomposition of profitability, not independent evidence. Stress fees, latency, slippage, gaps and stop failures. Require performance against both benchmarks without collapsing trade count.

### Gaps
- No performance numbers are established here. Retention requires prospective cohorts. A handful of demo fills can establish connectivity and protection behavior only.
