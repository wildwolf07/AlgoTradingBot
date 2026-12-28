import json
from pathlib import Path

import numpy as np

from archive import ASSETS
from execution import ACTIONS, TEST, TRAIN, D, estimate, labels, load, masks


def replay(scores, eligible, ys, start, end, threshold):
    daily = np.zeros((end - start) // D)
    matched = np.zeros_like(daily)
    log = []
    i = start
    while i < end - 32:
        if not eligible[i] or scores[i].max() < threshold:
            i += 1
            continue
        j = int(scores[i].argmax())
        y = ys[j]
        k = (i - start) // D
        for a in (j, j ^ 1):
            alt = ys[a]
            if alt.fill[i]:
                matched[k] += 0.5 * (alt.gross[i] - alt.cost[i])
        filled = y.fill[i]
        pnl = y.gross[i] - y.cost[i] if filled else 0.0
        daily[k] += pnl
        log.append(
            (
                i,
                j,
                filled,
                pnl,
                y.cost[i] if filled else 0.0,
                y.waiver[i] if filled else 0.0,
                scores[i, j],
            )
        )
        i += 2 + (int(y.duration[i]) if filled else 1)
    return daily, matched, np.array(log).reshape(-1, 7)


def interval(days):
    rng = np.random.default_rng(389)
    starts = rng.integers(len(days), size=(10000, len(days) // 3))
    ids = (starts[:, :, None] + np.arange(3)) % len(days)
    return np.quantile(days[ids].mean(axis=(1, 2)), [0.025, 0.975]).tolist()


def report(run):
    daily, match, log = run
    filled = log[log[:, 2] > 0]
    out = {
        "attempts": len(log),
        "fills": len(filled),
        "passive_fills": int((filled[:, 1] >= 2).sum()),
        "trades_day": len(filled) / len(daily),
        "idle_days": len(daily) - len(set(log[log[:, 2] > 0, 0] // D)),
        "net_day": daily.mean(),
        "interval": interval(daily),
        "paired_interval": interval(daily - match),
        "random_day": match.mean(),
        "waiver_day": daily.mean() + log[:, 5].sum() / len(daily),
        "worst_day": daily.min(),
        "gross_day": daily.mean() + log[:, 4].sum() / len(daily),
    }
    if len(filled):
        out.update(
            net_per_fill=filled[:, 3].mean(),
            win_rate=(filled[:, 3] > 0).mean(),
            forecast_per_attempt=log[:, 6].mean(),
            realized_per_attempt=log[:, 3].mean(),
        )
    return out


def run(asset):
    bars, x, risk, valid = load(asset)
    tick = 0.5 if asset == "BTCUSD" else 0.05
    ys = [labels(bars, risk, tick, *a) for a in ACTIONS]
    stress = [labels(bars, risk, tick, *a, stress=True) for a in ACTIONS]
    eligible = masks(valid)
    mask = eligible.copy()
    mask[:TRAIN] = False
    mask[TEST - 32 :] = False
    out = {}
    for name, inputs in [("full", x), ("candles", x[:, :21]), ("fixed", None)]:
        if inputs is not None:
            scores, prob = estimate(inputs, risk, valid, ys)
        else:
            scores = np.column_stack([x[:, 6], -x[:, 6], np.full((len(x), 2), -1e5)])
        # Top 2% of validation minutes. Freeze the actual score cutoff for June.
        q = float(np.quantile(scores[mask].max(axis=1), 0.98))
        modes = [("active", q), ("strict", 0.0)]
        if name == "full":
            # Post-hoc turnover sensitivity. No policy selection from these rows.
            modes.extend(
                (f"top{n}", float(np.quantile(scores[mask].max(axis=1), 1 - n / 100)))
                for n in [10, 25, 50]
            )
        for mode, cut in modes:
            if name == "fixed" and mode == "strict":
                continue
            key = name + "_" + mode
            result = replay(scores, eligible, ys, TEST, len(x), cut)
            adverse = replay(scores, eligible, stress, TEST, len(x), cut)
            out[key] = report(result)
            out[key]["threshold"] = cut
            out[key]["stress_day"] = adverse[0].mean()
            out[key]["validation_day"] = replay(scores, eligible, ys, TRAIN, TEST, cut)[
                0
            ].mean()
            if name == "full":
                np.savetxt(
                    f"data/{asset}-{mode}.csv",
                    result[2],
                    delimiter=",",
                    header="minute,action,fill,net,cost,waiver,prediction",
                )
        if name == "full":
            test = (
                eligible
                & (np.arange(len(x)) >= TEST)
                & (np.arange(len(x)) < len(x) - 32)
            )
            for j in (2, 3):
                p = prob[test, j]
                f = ys[j].fill[test]
                base = ys[j].fill[: TRAIN - 32].mean()
                out["passive_" + str(j)] = {
                    "brier": np.mean((p - f) ** 2),
                    "constant_brier": np.mean((base - f) ** 2),
                    "mean_p": p.mean(),
                    "observed": f.mean(),
                    "gross_given_fill": ys[j].gross[test][f].mean(),
                }
    return out


if __name__ == "__main__":
    results = {}
    for asset in ASSETS:
        results[asset] = run(asset)
        print(asset, results[asset]["full_active"], flush=True)
    Path("study.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
