"""Separate study of pre-deadline exit decisions. No entry alpha assumed."""

import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from market import DAY, history
from model import features

END = 1798416000 - 90 * DAY


def inputs(x, side, risk, path):
    return np.r_[
        x,
        side,
        risk,
        path.max() / risk,
        path.min() / risk,
        path[-1] / risk,
        1 + path[-1] / risk,
        1.6 - path[-1] / risk,
    ]


def dataset(rows):
    x, _ = features(rows)
    prices = np.array([[r[k] for k in ("open", "high", "low", "close")] for r in rows])
    for i in range(160, len(rows) - 34, 40):
        d = 1 if x[i - 2, 6] >= 0 else -1
        risk = np.clip(1.5 * np.std(x[i - 31 : i - 1, 0]) * np.sqrt(34), 25, 150)
        path = d * (prices[i : i + 34] / prices[i, 0] - 1) * 10000
        adverse = path.min(axis=1)
        favorable = path.max(axis=1)
        hits = np.flatnonzero((adverse <= -risk) | (favorable >= 1.6 * risk))
        k = hits[0] if len(hits) else 34
        if k < 28:
            continue
        early = path[28, 0]
        if not -risk < early < 1.6 * risk:
            continue
        late = (
            path[-1, 3]
            if k == 34
            else min(path[k, 0], -risk)
            if adverse[k] <= -risk
            else 1.6 * risk
        )
        yield (
            i // 1440,
            inputs(x[i - 1 + 28], d, risk, path[:28, 3]),
            risk,
            late - early,
            5.9 * (k >= 30),
        )


def experiment(symbol):
    day, x, r, y, f = map(np.array, zip(*dataset(history(symbol, 90, END))))
    fit = day < 60
    model = HistGradientBoostingRegressor(
        max_iter=60,
        max_leaf_nodes=6,
        min_samples_leaf=40,
        l2_regularization=10,
        learning_rate=0.05,
        early_stopping=False,
        random_state=42,
    )
    model.fit(x[fit], y[fit] / r[fit])
    hold = model.predict(x[~fit]) * r[~fit] > 7.9
    day, y, f = day[~fit], y[~fit], f[~fit]
    out = {
        "training_survivors": int(fit.sum()),
        "test_survivors": len(y),
        "holds": int(hold.sum()),
    }
    rng = np.random.default_rng(71)
    samples = rng.integers(30, size=(10000, 30))
    for name, delta in [("offer", y - f), ("standard", y)]:

        def total(v):
            return np.bincount(day - 60, weights=v, minlength=30)[samples].sum(axis=1)

        boots = total(hold * delta) / total(np.ones(len(y)))
        out[name] = {
            "always_close": 0,
            "always_hold": delta.mean(),
            "model": (hold * delta).mean(),
            "matched_random_expectation": hold.mean() * delta.mean(),
            "paired_interval": np.quantile(boots, [0.025, 0.975]).tolist(),
        }
    return out


if __name__ == "__main__":
    data = {s: experiment(s) for s in ["BTCUSD", "ETHUSD"]}
    print(data)
    Path("continuation.json").write_text(
        json.dumps(data, indent=2, allow_nan=False) + "\n"
    )
