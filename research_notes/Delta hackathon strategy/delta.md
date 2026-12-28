# Delta product and challenge analysis

## Which problem best fits the judges and the evidence we can collect?

### Takeaway
Choose **PS2, Smart Scalper**, initially BTCUSD and ETHUSD. The falsifiable proposition is that a trader's short-lived view can be executed repeatedly from a phone, and that the learned decision to enter, wait or keep the position through a fee deadline improves net outcomes against matched alternatives.

### Cited Findings
- The [official brief, Evaluation Process and Expectations](https://docs.google.com/document/d/1zUgTmlpIxV4c0KYIwr68IvQbmrRVRJzjmQI4A3JtS_0/edit) assigns 25 points to order flow, 15 to trader utility, 15 to Delta fit and originality, 10 each to revenue, frequency, acquisition and retention, and 5 to setup. It calls for a single app, a code repository with setup instructions, three phone designs for a web entry and a one-page explanation of operation, AI and shortcomings. The top 10–15 qualify for a live presentation the following day. The [organizer Q&A](https://community.delta.exchange/t/iit-madras-hackathon-problem-statement-q-a-thread/2821) directs a prior entrant to solve this event's new challenge.
- PS1 requires ongoing options hedging plus dynamic grids, three variants across four regimes and both futures and options orders on demo. PS3 requires all-futures monitoring, historical delistings, two benchmarks, three historical case studies and at least two contracts in demo. PS2 requires multiple closed trades, learned decisions, switching to options on sharp moves, exchange-side stops, an offer-aware comparison and a matched random baseline across trends, ranges and volatility. [Track specifications](https://docs.google.com/document/d/1zUgTmlpIxV4c0KYIwr68IvQbmrRVRJzjmQI4A3JtS_0/edit)
- Delta already supports [subscribing to managed strategies](https://community.delta.exchange/t/introducing-algo-marketplace-automated-strategies-that-trade-for-you/2398), [desktop visual strategy construction](https://www.delta.exchange/support/solutions?articleId=80001203367), [per-candle rule evaluation](https://www.delta.exchange/support/solutions?articleId=80001218244), and [live deployment with an exit button](https://community.delta.exchange/t/create-your-first-algo-bot-all-inside-delta-s-algo-builder/2725). [AlgoHub's other capabilities](https://community.delta.exchange/t/iit-madras-hackathon-problem-statement-q-a-thread/2821) include API assistance, TradingView automation, APIs and historical ticks.

### Inferences
- PS1 offers a convincing insurance story if historical executable option quotes and rolls can be reproduced. PS3 is compelling for breadth but demands a point-in-time universe. PS2 offers the cleanest small-universe test with an exchange-specific economic discontinuity. Its chief risk is insufficient edge after fees, especially during quiet demos. Do not force activity to compensate.
- Start with asset, direction, style, capital, session loss and duration. Present a compact editable suggestion for invalidation, leverage, trade count, target behavior and reaction after three consecutive losses. Show actual stop status, fill IDs, clock and plain-language reason on the live screen. Show competing net results and a fully reconciled close on the third screen.
- Measure incremental completed round trips and gross fees excluding GST and waived fees. For illustration, 100 users × 3 weekly sessions × 4 completed trades × $500 opening notional × 0.0002 maker rate gives $120 weekly gross opening fees, before discounts, costs or displacement of existing orders. This scenario is neither traction nor a forecast. Instrument first completed session, median and p90 time to deploy, sessions per week per active user and day-30 repeat use. Pilot measurements should include setup failures.

### Gaps
- No guaranteed score, observed retention, reliable contest deadline or evidence of realized profit follows from the cited materials. Avoid claiming a unique market first. The option switch is a real PS2 deliverable even if it does not trigger in a particular demo.

## What does a profitable trade have to overcome?

### Takeaway
Separate exchange-reported charges from two estimates on exactly the same fills, one assuming an eligible participant and one paying full fees. Keep a second experiment for how policy behavior changes if the offer disappears.

### Cited Findings
- [Official Futures Scalper Offer](https://www.delta.exchange/support/solutions?articleId=80001149608) specifies prior opt-in and KYC, partial closures, a 30-minute window on BTCUSD and ETHUSD and 15 minutes on other eligible futures. PAXGUSD, XAUTUSD and SLVONUSD are excluded, as are internal, corporate, RMM and MM users. The terms can change. The [Diwali add-on](https://www.delta.exchange/support/solutions?articleId=80001172745) expired November 19, 2026. Its opening-fee vouchers should never be treated as current cash earnings.
- [Delta's fee walkthrough](https://www.delta.exchange/blog/how-to-minimize-your-crypto-trading-fees-and-keep-more-profit) gives standard futures maker/taker rates of 0.02%/0.05% of notional, options at 0.01% of underlying notional capped at 3.5% of premium, and GST of 18% on fees. A crossing limit can be a taker. [BTCUSD metadata](https://api.india.delta.exchange/v2/products/BTCUSD) showed 0.001 BTC per contract and 0.0002/0.0005 when checked. [Fee calculator](https://www.delta.exchange/fees) also shows GST and settlement charges.

### Inferences
- For linear futures with side s in {−1,+1}, quantity Q in underlying and actual average fills A,B, realized net is sQ(B−A) − entry fees − exit fees − net funding paid. For a standard taxable fee estimate at fill price P use 1.18 × Q × P × r. At similar prices maker→taker costs 8.26 bp without and 2.36 bp with eligibility. Taker→taker costs 11.80 and 5.90 bp respectively. Compare fills with the decision mid to explain spread and execution shortfall, avoiding double counting them in realized P&L. Reconcile tax and actual fee rounding separately.
- One BTC opened maker at $60,000 and sold taker at $60,100 incurs $14.16 and $35.459 including GST. Net is $50.381 without and $85.84 with the waiver before funding. With symmetric gross ±15 bp and fixed cost 8.26 bp, break-even win probability is (15 + 8.26)/30 = 77.53%. At cost 2.36 bp it is 57.87%. Actual asymmetric net winners W and absolute net losers L give L/(W+L) conditional on nonzero outcomes. Report sample counts, flats and undefined results if one class is missing.
- At the last safe exit time compare the conditional future executable liquidation value against closing now. Hold only when expected incremental signed price gain exceeds the additional expected fee, incremental slippage, funding and a downside allowance, within the remaining mandate. The entry fee is sunk. Base the clock on exchange opening fills, reserve measured latency, and count only qualifying closed quantity. Avoid stacking positions to remove ambiguous lot matching. An option purchase needs its own premium spread, fees, full-premium risk budget, expiry and executable exit scenarios. A large absolute move alone does not imply a profitable option.

### Gaps
- Public terms do not establish testnet credit, exact boundary inclusivity, or allocation across mixed-age lots. Default to conservative full-fee sizing, track eligibility hypothetically and compare with actual fill charges. Verify current contract-level fee schedules before demo.

## How should the team prove it works?

### Takeaway
Prioritize a complete demo-account lifecycle and independently reproducible tests that distinguish successful execution from positive expected returns.

### Cited Findings
- The [brief](https://docs.google.com/document/d/1zUgTmlpIxV4c0KYIwr68IvQbmrRVRJzjmQI4A3JtS_0/edit) allows live public data but requires testnet product IDs, approved IP, server-side demo credentials and real, unscripted demo fills. [API docs](https://docs.delta.exchange/) document attached brackets and a single position-level bracket per contract. [Trading-band rules](https://guides.delta.exchange/delta-exchange-india-user-guide/exchange-sop-and-policies/allowed-trading-bands) explain how a market order, triggered stop or bracket may leave a resting limit at the band. IOC can cancel the residual.

### Inferences
- Use an isolated demo account. Preflight no unrelated orders or positions, product mappings, usable depth, host connectivity and attached stop behavior. Record decision, exchange acknowledgment, fill, protection verification and final reconciliation separately. If disconnected, reconnect by reading exchange state before sending more orders. Stop must disable new entries, cancel remaining entries, reconcile partial executions, reduce exposure and confirm flatness before declaring completion. Preserve protection during closing. Never promise zero overshoot from gaps.
- Pre-register contiguous sessions, cost assumptions and regime labels. Compare identical market streams, size rules, targets, stops, order policy and time limits with random entries over many seeds plus the fixed style rule. Publish all sessions, including no fills, losses, missed limits, fill ratio, window capture, net P&L, drawdown and paired uncertainty. A positive difference versus random can coexist with losing money. Replay cannot replace the live demonstration.

### Gaps
- A successful credentialed run and observed protective stops must be evidenced separately. Public APIs and simulated fills alone cannot establish either.
