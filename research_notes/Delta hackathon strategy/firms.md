# Public quant research for the Smart Scalper

## How should the bot decide whether to post or cross?

### Takeaway
Compare the expected net value per opportunity, including what actually happens after a passive order fills. Track the results of all attempts.

### Cited Findings
- Jane Street's market-making exercise explicitly balances expected profit, probability of execution, and downside relative to available capital. The next section introduces adverse selection. See pp. 9–10 of [Probability & Markets](https://www.janestreet.com/static/pdfs/trading-interview.pdf).
- A narrower spread or a smaller quantity can express different degrees of confidence and inventory risk in a simplified fair-value example. [Jane Street, The language of market making](https://www.janestreet.com/language-of-market-making/)
- IMC illustrates how adverse inventory moves can wipe out the margin implied by a quoted round trip. Its example uses a currency exchange desk. [IMC, What is a market maker?](https://www.imc.com/ap/articles/what-is-a-market-maker)
- HRT describes decomposing the decision into prediction, optimization and execution. Its example of an apparently profitable position too large to liquidate highlights why an arbitrary end-of-horizon mark can mislead. [HRT, Applying Artificial Intelligence to Trading](https://www.hudsonrivertrading.com/hrtbeat/ai-trading/)

### Inferences
- Proposed estimator for a passive order with time-to-live τ and no chase on expiry, treating the fill size Q as discrete and C as all residual trading costs in quote currency,

  V(post | x) = Σ(q>0) P(Q=q | x,post,τ) E[q m s (P_exit − P_fill) − C | Q=q,x,post,τ].

  Here m is underlying quantity per contract, s is +1 for a buy or −1 for a sell, and prices are volume-weighted executable prices. The zero-fill outcome adds zero realized P&L. For a reprice policy add the expected value of its subsequent actions, conditional on the unfilled quantity and updated state. Compare against crossing now on the same market event and the same session limits. Never deduct spread or depth slippage twice when already reflected in prices.
- Estimate signed markouts at 1, 5 and 30 seconds, measured as s × (future mid − fill price) in basis points of fill price. Compare with the signed move from the mid at execution to isolate drift from initial spread capture. Report both by fill type, spread and volatility. A high passive fill ratio with severe negative drift is a warning. Markouts diagnose execution and do not replace exit P&L.
- Reserve risk against full outstanding quantity until cancellation is confirmed. Protect partial positions on the exchange and reconcile fills that arrive during cancellation before sending a replacement. Estimate liquidation at the available bid for longs or ask for shorts, walking depth for larger size.

### Gaps
- These sources provide intuition and research design. They publish no validated edge for this particular venue. A market maker's two-sided inventory problem differs from a trader's directional session. Queue priority, fill probabilities and markouts require local measurement. Candles alone cannot establish passive fills.

## How can the team show that a model survives real execution?

### Takeaway
Treat data freshness, action latency and model ablations as measurable claims. Bind the offer clock to actual execution records.

### Cited Findings
- Citadel Securities separates replay throughput from response latency and shows why timing all events together can conceal the rare path that sends an order. It proposes measuring order, cancel and no-action paths separately. [Citadel Securities, If You Can’t Measure It, You Can’t Improve It!](https://www.citadelsecurities.com/careers/career-perspectives/if-you-cant-measure-it-you-cant-improve-it/)
- HRT discusses data provenance, estimating the incremental predictive value of a new input and testing the economic significance of an apparent forecasting improvement. [HRT, How HRT Thinks About Data](https://www.hudsonrivertrading.com/hrtbeat/how-hrt-thinks-about-data/)
- Jump highlights distribution shifts, low signal-to-noise, data hygiene and live inference constraints. This is a first-party overview, with no published benchmark for this application. [Jump Trading, AI and machine learning](https://www.jumptrading.com/ai-ml)

### Inferences
- Record local monotonic times for receipt, decision, send, acknowledgement, fill notification and protection confirmation. Keep exchange timestamps separately. Show counts, p50, p95 and worst elapsed times separately for entries, cancels, exits and stop acknowledgements. A percentile from a handful of orders is weak evidence. Use acknowledgement as an operational measurement, never as proof of execution.
- Compare closing now with holding by computing expected incremental executable P&L minus the *change* in closing fees and funding. Entry fees are sunk. Include the probability that a close request misses the deadline even if sent before it. Replay exit timing under measured delays and a stressed tail, including partial closes. A mandatory risk exit always takes precedence.
- Start with a deterministic style trigger. Add each learned input family on identical held-out sessions. Track model calibration, completed trades, net change after costs and the worst session. Repeat with stale order-book snapshots and doubled execution delay. If historical inputs are unavailable, label the comparison as a candle-only study and report prospective order-book evidence separately.
- Keep a record of rejected, expired and partial attempts alongside completed trades. Use timestamps actually available to the decision process, preserve model versions and replay identical inputs to test for decision drift.

### Gaps
- The firms do not establish Delta's offer terms, exchange timestamp semantics, latency, tax treatment or available native stop behavior. Verify those independently. No proprietary models or performance results are claimed here.
