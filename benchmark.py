import hashlib
import json
import sys
from pathlib import Path

import numpy as np

from market import history
from model import COST, OFFER, H, features, fit, outcomes, predict

DAY = 1440
TRAIN = 60 * DAY


def simulate(start, x, p, y, t, policy, rng):
    i = start
    trades = []
    while i + H + 1 < start + 120 and len(trades) < 4:
        side = int(x[i, 6] < 0)
        if policy == "random":
            side = int(rng.integers(2)) if rng.random() < 0.055 else None
        elif policy == "coin":
            side = int(rng.integers(2)) if p[i].max() > COST else None
        elif policy == "model":
            side = int(p[i].argmax()) if p[i].max() > COST else None
        elif abs(x[i, 6]) < 20:
            side = None
        if side is None:
            i += 1
            continue
        trades.append(float(y[i, side]))
        i += int(t[i, side]) + 2
    return trades


def stats(a):
    net = a - COST
    wins = net[net > 0]
    losses = -net[net < 0]
    be = (
        losses.mean() / (wins.mean() + losses.mean())
        if len(wins) and len(losses)
        else None
    )
    return {
        "trades": len(a),
        "win": float((net > 0).mean()) if len(a) else None,
        "break_even": be,
    }


def run(asset, test):
    rows = history(asset)
    x, r = features(rows)
    y, t = outcomes(rows, r)
    models = fit(x, y, r, TRAIN)
    p = predict(models, x, r)
    a, b = (75, 90) if test else (60, 75)
    starts = range(a * DAY, b * DAY, 120)

    def regime(i):
        returns = x[i : i + 120, 0]
        if np.std(returns) > 10:
            return "volatile"
        return "trend" if abs(returns.sum()) > np.linalg.norm(returns) else "range"

    group = np.array(list(map(regime, starts)))
    rng = np.random.default_rng(1701)
    results = {
        "sha256": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    }
    pnl = {}
    for policy in ["model", "momentum", "random", "coin"]:
        runs = [
            [simulate(i, x, p, y, t, policy, rng) for i in starts]
            for _ in range(50 if policy in ("random", "coin") else 1)
        ]
        gross = np.array([[sum(s) for s in sessions] for sessions in runs]).mean(axis=0)
        count = np.array([[len(s) for s in sessions] for sessions in runs]).mean(axis=0)
        pnl[policy] = net = gross - count * COST
        results[policy] = dict(
            **stats(np.array([v for run in runs for s in run for v in s])),
            seeds=len(runs),
            trades_per_session=count.mean(),
            net_bp=net.mean(),
            waiver_bp=(gross - count * OFFER).mean(),
            worst_session_bp=net.min(),
            regimes={
                k: [int(sum(group == k)), net[group == k].mean()]
                for k in sorted(set(group))
            },
        )
    for other in ["random", "momentum", "coin"]:
        days = (pnl["model"] - pnl[other]).reshape(-1, 12).mean(axis=1)
        results["paired_" + other] = np.quantile(
            rng.choice(days, (10000, len(days))).mean(axis=1), [0.025, 0.975]
        ).tolist()
    return results


if __name__ == "__main__":
    test = "--test" in sys.argv
    result = {s: run(s, test) for s in ["BTCUSD", "ETHUSD"]}
    name = "test" if test else "diagnostic"
    Path(name + ".json").write_text(
        json.dumps(result, indent=2, allow_nan=False) + "\n"
    )
    print(json.dumps(result))
