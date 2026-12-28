# Can Pulse trade frequently and still make money?

**No tested policy cleared the acceptance criteria.** A passive-first entry can sometimes reduce cost on an existing trade. A trader initiating new trades to capture that saving would still have to offset adverse selection, the remaining entry cost and the exit cost. The numerical results below concern simulations. No private order calls were made.

[Pre-fit protocols](../BOOK_PROTOCOL.md) · [BTC and ETH](../study.json) · [Sparse instruments](../sparse.json) · [Routing](../routing.json) · [Fresh pricing](../fresh.json) · [Delta book](../micro.json) · [Short-lived orders](../ticks.json)

## A useful negative result

I chose 12 completed trades per contract per day as a minimum for this retail session bot. The directional model must earn positive full-cost returns under ordinary and adverse execution. The 95% lower bounds on mean daily P&L and improvement over a matched coin flip must both exceed zero. These are screening criteria. Passing them would still require prospective replication, multiple-testing controls and exchange fills.

The June 2026 holdout covered 30 calendar days. Units below are basis points of constant per-trade notional summed by day, averaged over all days. Do not read them as compound returns on capital. One basis point is 0.01%.

| Policy | Trades/day | Gross/day | Net/day | Waiver/day | Stressed net/day |
|---|---:|---:|---:|---:|---:|
| BTC positive score | 1.23 | −2.85 | −14.27 | −6.99 | −16.73 |
| BTC activity threshold | 4.77 | −13.02 | −57.15 | −29.04 | −66.36 |
| BTC top quarter* | 13.10 | −38.89 | −160.17 | −82.90 | −186.12 |
| ETH positive score | 1.43 | −23.07 | −36.33 | −27.89 | −39.20 |
| ETH activity threshold | 7.23 | −21.08 | −88.05 | −45.38 | −108.32 |
| ETH top quarter* | 20.17 | −66.70 | −253.42 | −134.46 | −293.27 |

The activity cutoff is the 98th percentile of validation scores. The starred rows come from a **post hoc** sensitivity sweep using the 90th, 75th and 50th percentile thresholds. Actual test turnover changes with the score distribution. At the top-quarter threshold, the 95% intervals for mean daily net were [−276.61, −73.19] BTC and [−316.00, −193.42] ETH. Even eliminating every modeled cost would leave negative average P&L. The two assets share market shocks, so these are separate tests, not independent replications.

For ZEC and HYPE, about 21% and 58% respectively of the 90-day minute slots lacked a usable print or had zero volume. The extra liquidity checks still allowed 32.07 and 19.47 simulated trades per day in June when every eligible setup was attempted. Mean net per fill was −23.38 and −22.54 bp. These exploratory results use a separate sparse-market model with a worse-of-mark-and-print liquidation proxy and additional friction. The strict ZEC policy had no fills. Treat quote availability as unproven.

## What the learner estimates

For each action $a$ (side and order type) let $F$ denote execution, $s$ the sign, $P$ and $X$ the entry and exit prices, and $c$ the sum of fees and execution friction in bp. Gross return is $G=10^4s(X/P-1)$. Abandoning an unfilled attempt gives the single-attempt value

$$
Q(x,a)=\Pr(F=1\mid x,a)\, E[G-c\mid F=1,x,a].
$$

The model estimates fill probability with gradient-boosted classification and conditional payoff divided by ex ante volatility with a second tree ensemble. It rescales to bp before ranking. The passive buy Brier score fell from 0.1466 to 0.1451 for BTC and from 0.1458 to 0.1449 for ETH relative to constant training frequencies. These are tiny gains in forecasting a **simulated** fill event. Neither establishes profitable timing. Ranking negative values by expected loss per attempt can favor improbable fills. The strict policy therefore requires positive value. Turnover experiments deliberately relax this constraint outside the app.

The first 45 days train the trees and the next 15 set activity cutoffs. The final 30 days receive no fitting. A 32-minute purge separates label windows. The model combines Delta price, volume, mark premium and OI changes with Binance USD-M taker fraction, cross-venue basis and nested 20 and 100 bp depth. Only prior observations enter rolling features. A completed-minute delay separates features and eligibility. Historical archives lack receive times, so the delay is an assumption. A separate candle-only model isolates the broader feature set, not the marginal contribution of each feed.

Market orders assume 5.9 bp fees and 1 bp additional execution cost per leg. Passive fills assume 2.36 bp entry fees, a nonmarketable arrival and a one-tick trade through. Stops take priority, adverse gaps receive the worse open, and passive fills get no same-bar take profit. The stress test doubles penetration and adds two bp round trip. The hypothetical waiver removes the closing commission only, at exit notional. The simulation excludes windows crossing assumed eight-hour UTC funding boundaries. Real settlement times, order latency, taxes, exact fees, price bands and liquidity must be verified for each contract. See [Delta fees](https://www.delta.exchange/fees), [offer terms](https://www.delta.exchange/support/solutions?articleId=80001149608) and [API documentation](https://docs.delta.exchange/).

The matched comparator averages both sides at each chosen time and route, including zero for no fill. It is a conditional attribution calculation. Different holding times mean it cannot represent a separately executable random portfolio. The uncertainty calculations resample three-day circular blocks 10,000 times. They measure calendar variability conditional on the model and fill assumptions. They do not capture model selection, historical data revisions or systematic execution errors.

## What the live book adds

Delta's archived trade-file endpoint required authentication. Public [Delta WebSocket](https://docs.delta.exchange/) captures supplied 15-level snapshots and aggressor trades with local receipt times. [Binance depth archives](https://data.binance.vision/?prefix=data/futures/um/daily/bookDepth/) supplied separate historical aggregate buckets. They cannot reconstruct Delta queue priority.

For bids $b$ and asks $a$ at the touch with sizes $B,A$, use $I=(B-A)/(B+A)$ and weighted price $m^*=(aB+bA)/(B+A)$. Relative to midpoint $m$, the displacement is $(a-b)I/2$. For each rank, bid flow is the new size on improvement, the negative old size on deterioration, and the size difference if unchanged. Subtract the analogous ask flow and aggregate over levels 1, 2–5 and 6–15, normalizing by visible depth. Add signed taker volume over the prior three receipt-time seconds. Snapshot changes miss intermediate events. They approximate flow.

[Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402) and [Xu, Gould and Howison](https://arxiv.org/abs/1907.06230) motivate these impact features. Contemporaneous price explanation alone provides no tradable forecast. [Gould and Bonart](https://arxiv.org/abs/1512.03492) study one-tick prediction. [Albers et al.](https://arxiv.org/abs/2502.18625) motivate conditioning on actual execution and measuring adverse selection.

In the seven-minute capture, a standardized ridge regression trained on the first half predicted the five-second direction on 52.6% of moving BTC observations and 58.3% for ETH. Predictions were evaluated after 250 ms assumed order latency using the first later exchange book. Each instrument had just 34 nonoverlapping test markouts. Mean after bid/ask, fees and 2 bp round-trip slippage was −14.02 bp BTC and −14.26 bp ETH. The shorter capture overlaps the first and cannot be pooled as independent evidence. Its ZEC and HYPE books failed the sample-size requirement. These brief runs test mechanics, not stability.

## Equal-volume execution

A trader who must finish the entry faces a different objective. For side $s$, immediate executable price $P_0$, actual paid price $P_a$ and fee/friction $f_a$ in bp, define relative saving

$$
S = f_0 - 10^4 s(P_a/P_0-1)-f_a P_a/P_0.
$$

On misses $P_a$ is the fallback price. Ignoring missed orders would produce an upward bias. In March, with 2,232 scheduled entry instructions per instrument, the learned post-or-cross policy saved 0.80 bp on BTC and 0.78 bp on ETH versus immediate entry. The corresponding three-day bootstrap intervals were [0.55, 1.05] and [0.48, 1.11]. The BTC policy matched always attempting a passive order exactly. ETH's incremental benefit over that simple rule was 0.015 bp with a confidence interval spanning zero. Stress reversed both savings.

A December 2025 replication priced one tick behind an arrival print proxy. It gave 3.02 bp BTC and 3.06 bp ETH savings. Removing half of qualified fills randomly, requiring deeper penetration and worsening fallback reduced that to 0.72 and 0.69 bp. Removing the **most beneficial** half instead gave −0.95 and −1.60 bp. A candle cannot identify which orders would have executed before cancellation.

In the seven-minute real book replay a three-second passive attempt required both an opposing public print through the price and a corroborating quote move before fallback. Both sides are hypothetical alternatives at each timestamp. The 92 BTC and 93 ETH decision times imply savings of 0.52 and 0.41 bp per instruction. Charging 1 additional bp on every nonfill reverses the result. If fill fraction is $p$ and base saving is $S$, the break-even extra charge is $S/(1-p)$, only 0.64 bp BTC and 0.48 bp ETH. These are execution savings relative to paying taker costs. Even a positive saving leaves a positive cost to trade.

## Reproduction

Run from the repository root after installing requirements. Keep the local cache private. Network downloads require several hundred MB.

```sh
export OMP_NUM_THREADS=1
python archive.py
python study.py
python alts.py
python sparse_study.py
python routing_data.py
python routing.py
python fresh.py
python -m unittest -v
python verify.py
python app.py
```

Open [the local execution lab](http://127.0.0.1:8791/lab). The committed JSON files are sufficient for the dashboard. The exact raw captures remain in the original worktree under data/. The verifier checks their hashes and statistics when present. Missing captures are reported. To record a new observation run the following and substitute the printed path in both analysis commands.

```sh
python stream.py --seconds 600
python micro.py data/book-TIMESTAMP.jsonl.gz
python tick_route.py data/book-TIMESTAMP.jsonl.gz
```

A meaningful next test needs multiple market regimes with order acknowledgements, cancel timestamps and actual fill reports. Compare immediate entry and short passive attempts at preassigned decision times on a dedicated demo account. Reconcile every missed or delayed exit. Demo fills also need comparison with public-market depth because testnet liquidity may differ. Until then the research paths remain isolated from execution.
