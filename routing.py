"""Evaluate equal-volume entry implementations, never treating a missed fill as zero cost."""

import json
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor

from archive import ASSETS
from market import history
from model import features
from routing_data import END_Q1

D = 1440
CUT = 59 * D


def cost_paths(bars, tick, side, stress=False):
    o, h, l, c = bars.T
    p = np.roll(o, -2)
    backup = np.roll(o, -3)
    limit = side * np.floor(side * c * (1 - side * 0.0003) / tick) * tick
    can_post = side * (p - limit) > 0
    extreme = np.roll(np.where(side > 0, l, h), -2)
    filled = can_post & (side * (limit - extreme) >= tick * (1 + int(stress)) - 1e-8)
    if stress:
        filled &= np.random.default_rng(641).random(len(c)) > 0.5
    price = np.where(filled, limit, np.where(can_post, backup, p))
    friction = np.where(filled, 2.36, 6.9 + stress * can_post)
    # The arrival last-trade open is a proxy, not an observed midpoint.
    shortfall = 1e4 * side * (price / p - 1) + friction * price / p
    return 6.9 - shortfall, filled, can_post


def ci(values):
    rng = np.random.default_rng(271)
    days = values.reshape(31, 72).mean(axis=1)
    blocks = rng.integers(31, size=(10000, 11))
    idx = ((blocks[:, :, None] + np.arange(3)) % 31).reshape(10000, -1)[:, :31]
    return np.quantile(days[idx].mean(axis=1), [0.025, 0.975]).tolist()


def run(symbol):
    tick = 0.5 if symbol == "BTCUSD" else 0.05
    data, mark, oi = [
        history(pref + symbol, 90, END_Q1) for pref in ("", "MARK:", "OI:")
    ]
    bars = np.array(
        [[row[k] for k in ("open", "high", "low", "close")] for row in data]
    )
    x, _ = features(data)
    premium = 1e4 * np.log(bars[:, 3] / np.array([r["close"] for r in mark]))
    interest = np.array([r["close"] for r in oi])
    change = np.diff(interest, prepend=interest[0])
    time = np.arange(len(x))
    training = (time >= 120) & (time < CUT - 4)

    def design(side):
        return np.column_stack(
            [
                x,
                change,
                premium * side,
                x[:, 0] * side,
                x[:, 3] * side,
                x[:, 6] * side,
                side,
            ]
        )

    signs = [np.full(len(x), d) for d in [1, -1]]
    design_train = np.vstack([design(side)[training] for side in signs])
    reward = np.concatenate(
        [cost_paths(bars, tick, side)[0][training] for side in signs]
    )
    model = HistGradientBoostingRegressor(
        max_iter=55,
        max_leaf_nodes=8,
        min_samples_leaf=200,
        learning_rate=0.05,
        early_stopping=False,
        random_state=15,
    ).fit(design_train, reward)
    # Minutes 5 and 25 of each 40 minute pair. Feature timestamp minute 3 and 23.
    select = (time >= CUT) & (time % 20 == 3)
    coin = np.random.default_rng(451).choice([-1, 1], len(x) // 40)
    random_side = np.repeat(coin, 40) * np.where(time % 40 < 20, 1, -1)
    out = {}
    for label, side in [
        ("scheduled", random_side),
        ("reversion", np.where(x[:, 6] > 0, -1, 1)),
    ]:
        reward, filled, can = cost_paths(bars, tick, side)
        stressed = cost_paths(bars, tick, side, True)[0]
        score = model.predict(design(side)[select])
        for name, post in [
            ("learned", score > 0),
            ("simple", np.ones_like(score, bool)),
        ]:
            savings = post * reward[select]
            passive = post & filled[select]
            miss = post & can[select] & ~passive
            stress = post * stressed[select]
            out[label + "_" + name] = {
                "instructions": len(post),
                "passive": int(passive.sum()),
                "fallback": int(miss.sum()),
                "saving_bp": savings.mean(),
                "interval": ci(savings),
                "stress_bp": stress.mean(),
                "stress_interval": ci(stress),
                "saving_on_fills": savings[passive].mean(),
                "saving_on_misses": savings[miss].mean(),
                "vs_simple": (savings - reward[select]).mean(),
                "vs_simple_interval": ci(savings - reward[select]),
            }
    return out


if __name__ == "__main__":
    data = {s: run(s) for s in ASSETS}
    Path("routing.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    print(data)
