# Pulse · A scalping session with a deadline

**Trader problem.** A trader can hold a short-term view without having time to watch each entry or remember the closing-fee deadline. Pulse turns that view into a session with a fixed duration, direction, capital, loss budget and trade count.

**Decision.** Two boosted tree models forecast the gross outcome of a long and a short trade with volatility-scaled stops and targets. Pulse compares the best permitted forecast with estimated costs. It adjusts the score for recent outcomes of the same setup. Losing streaks trigger a break or end the session. Size stays at one lot. A sharp forecast can route to a purchased option when its full premium fits the risk budget and a first-order move estimate clears costs.

**Execution.** The demo adapter discovers the testnet contract and sends a marketable immediate-or-cancel limit with an attached protective bracket. It checks protection, watches momentum and the fee window, and attempts a reduce-only close on stop. The summary separates modeled savings from actual fill commissions. A counterfactual saving is never a confirmed credit.

**What we learned.** In 360 held-out asset sessions the system lost less than frequent random entries. Randomizing direction at the same entry gate erased convincing evidence of predictive advantage. The two assets produced only 61 trades combined. On 1,853 separate surviving positions, waiting past the assumed closing-fee deadline cost around five basis points compared with exiting early. Pulse therefore defaults to exiting by minute 28 on demo.

**What remains.** Replay and mocked execution have been tested. Signed demo fills, exchange protection, option routing, restarts and actual fee treatment still require verification. Current defaults are editable presets. Minute bars cannot establish fill quality or guarantee loss limits. The next evaluation must improve both completed trades and net outcomes at comparable turnover. No profitability or retention claim is warranted.
