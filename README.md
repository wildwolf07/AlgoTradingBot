# Pulse · Delta × IIT Madras

A mobile-first session manager for [Problem 2, Smart Scalper](https://docs.google.com/document/d/1zUgTmlpIxV4c0KYIwr68IvQbmrRVRJzjmQI4A3JtS_0/edit). Historical replay works locally. The testnet integration needs verification with an isolated demo account. **No demonstrated trading edge.**

[Research report](reports/Delta%20hackathon%20strategy.md) · [Primary sources and notes](research_notes/Delta%20hackathon%20strategy) · [Study design](PROTOCOL.md) · [One-page brief](NOTE.md) · [Three phone designs](mobile.html)

## Order-book research

[Execution study and equations](reports/Execution.md) · [Pre-fit criteria](BOOK_PROTOCOL.md) · [Interactive execution lab](http://127.0.0.1:8791/lab)

The high-turnover experiments failed the net-profit criteria. The strongest cost-reduction result was sensitive to adverse fill selection. The dashboard lets you vary nonfill costs and compare gross, fee-adjusted and hypothetical waived results. The new research code is isolated from the demo adapter. Run the web server below to explore the committed results without downloading the research data.

## Run locally

Use Python 3.13, tested on macOS. Clone the branch or enter its existing worktree.

```sh
git clone --branch research/delta-iitm https://github.com/wildwolf07/AlgoTradingBot.git pulse
cd pulse
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export OMP_NUM_THREADS=1
python -m unittest -v
python market.py
python app.py
```

Open [Pulse](http://127.0.0.1:8791) using the numeric address. Start Replay. First use trains the model locally. The default 3 December 2026 10:00 UTC window was selected for activity. It closes four historical trades at −$0.0409 total with default settings. Change the date to see quiet windows. The local HTML file mobile.html presents all three design states side by side.

## Evidence

```sh
python benchmark.py
python benchmark.py --test
python continuation.py
python capture.py --samples 12
```

Data comes from Delta India public candles. Two adjacent 90-day windows total 518,400 one-minute observations across two contracts. The cache lives under data/. Re-running against revised data may change hashes. The capture tool writes forward snapshots with book depth, recent taker imbalance, open interest and funding to data/forward.jsonl. Use available_us as the earliest feature timestamp. The snapshots are asynchronous and successive trade windows overlap. They are excluded from historical training.

### Entry study

Fit two gradient-boosted regressors per asset on realized gross barrier returns divided by risk. Each decision uses completed-bar returns, ranges, volume, position in the recent range and time of day. Risk is 30-minute return standard deviation times √20 clipped to 15–100 bp. Take profit at 1.6 times risk. Enter after a one-minute delay if predicted gross return clears 13.8 bp. The benchmark ignores the offer when deciding, then reprices the same fills with a hypothetical waiver. Costs assume two 5.9 bp taker fees including GST and 2 bp total execution friction. See [fees](https://www.delta.exchange/fees) and [offer](https://www.delta.exchange/support/solutions?articleId=80001149608).

[Test](test.json) covers 13–27 December 2026 UTC, 180 two-hour sessions per asset including idle sessions. Values are mean summed basis points per session on constant trade notional. They are not returns on account equity.

| Asset | Model | Model with waiver | Momentum | Random | Same gate, coin side | Trades | Win / break-even |
|---|---:|---:|---:|---:|---:|---:|---:|
| BTCUSD | −4.19 | −2.91 | −48.40 | −40.30 | −3.08 | 39 | 35.9% / 57.8% |
| ETHUSD | −0.65 | +0.07 | −46.62 | −39.80 | −2.14 | 22 | 36.4% / 41.2% |

Momentum follows a 20 bp move in ten minutes. Random enters with probability 0.055 per eligible minute and chooses either direction equally. Coin uses the model's gate but randomizes side, so subsequent entry times can differ. Both stochastic policies average 50 paths. Their trade counts pool all paths and worst session uses the path average. The initial [diagnostic](diagnostic.json) was regenerated with the added coin control. The holdout was frozen before testing.

The 95% day-bootstrap interval for model minus coin spans zero for BTC [−6.00, 3.04] and ETH [−2.53, 5.60]. Low turnover explains much of the apparent improvement. The JSON reports regime counts and mean net bp. Volatile means minute volatility above 10 bp, trend means absolute cumulative return exceeds the Euclidean norm of returns among remaining sessions. Everything else is range. Fifteen days limit inference.

### Deadline study

[Continuation results](continuation.json) cover 30 August through 28 September 2026 after 60 training days. Relative to closing at minute 28, holding to minute 34 or an earlier barrier cost 5.24 bp on BTC and 5.17 bp on ETH with the hypothetical waiver. With standard charges, changes were +0.59 and +0.65 bp. The learned policy held only 2 of 938 and 4 of 915 times. Neither result justifies replacing the early close. These are conditional differences on separate mechanical entries. Intrabar execution, exact deadline latency and eligibility remain assumptions.

## Demo runbook

1. Use a dedicated empty [Delta demo account](https://demo.delta.exchange) with its server IP approved. Set DELTA_DEMO_KEY and DELTA_DEMO_SECRET privately in the server environment before startup. Never put keys in chat, HTML or Git. No production order host exists. [Delta API reference](https://docs.delta.exchange/).
2. Keep the local server and demo account visible. Select Demo only during supervised tests. The server checks the chosen product for existing orders and positions. Do not run other strategies in the account. Verify the contract lot, leverage and attached bracket on Delta. A missing stop triggers a flatten attempt. An unfilled IOC waits for a new decision.
3. Check the entry and exit fills, commissions and flat position against the UI. Test Stop during an open position. In Review, inspect the exchange immediately and reconcile any residuals before restarting. Network failure, gaps, trading bands and process death can defeat local limits. The process has no durable restart reconciliation.
4. Do not expose this single-user HTTP server publicly. A hosted demo needs authenticated access, persistent order state, approved egress IP and supervised testnet acceptance.

## Release gates

- Verify signed testnet requests, bracket creation, reduce-only exits, demo commissions, taxes, offer enrollment and funding timestamps. Capture several genuine round trips. No signed requests have been verified.
- Improve entry quality and activity together. Train on executable bid/ask markouts, evaluate with matched turnover, adverse fill selection, delayed fills and fresh forward data. Do not tune on the published tests.
- Validate live-only changes separately. Demo uses current quotes, immediate IOC attempts, a trailing exit, momentum checks, early exit by minute 28 and a long-option candidate on strong forecasts. The option comparison uses first-order delta, spread and a full premium budget. Expiry, theta and volatility shifts need validation. The replay uses futures, simulated fills, and a 20-minute timeout. Both app modes add bounded recent style feedback and user constraints beyond the frozen benchmark.
- Replace fixed editable setup defaults with validated suggestions. Measure setup time, offer-window share, actual fill rate and retention before making product claims. Publish only after demo verification.
