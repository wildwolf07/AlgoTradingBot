"""One-lot counterfactual outcomes and action-value estimation, all returns in bp."""

from dataclasses import dataclass
from datetime import timedelta

import numpy as np
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)

from archive import END, FIRST, ROOT
from market import history
from model import features, rolling

D = 1440
H = 12
TRAIN = 45 * D
TEST = 60 * D
ACTIONS = ((1, False), (-1, False), (1, True), (-1, True))


def load(symbol):
    rows = history(symbol, 90, END)
    x, risk = features(rows)
    candles = np.array([[r[k] for k in ("open", "high", "low", "close")] for r in rows])
    c = candles[:, 3]
    panel = np.vstack(
        [np.load(ROOT / f"{symbol}-{FIRST + timedelta(days=i)}.npy") for i in range(90)]
    )
    clock = panel[:, 0]
    np.testing.assert_array_equal(clock, END - 90 * 86400 + 60 * np.arange(len(rows)))
    other = []
    for prefix in ("", "MARK:", "OI:"):
        data = history(prefix + symbol, 90, END) if prefix else rows
        np.testing.assert_array_equal(clock, [row["time"] for row in data])
        other.append(np.array([r["close"] for r in data]))
    _, mark, oi = other
    _, px, vol, buy, count, b, age, a, _, wide_b, _, wide_a, _ = panel.T
    flow = (2 * buy - vol) / np.maximum(vol, 1e-9)
    inside = (b - a) / (b + a)
    outer = ((wide_b - b) - (wide_a - a)) / np.maximum(wide_b + wide_a - a - b, 1e-9)
    extra = [
        age,
        np.log1p(vol),
        np.log1p(count),
        np.log1p(b + a),
        np.log1p(wide_a + wide_b),
        flow * inside,
    ]
    for series in (
        inside,
        outer,
        flow,
        1e4 * np.log(c / px),
        1e4 * np.log(c / mark),
        1e4 * np.diff(np.log(oi), prepend=np.log(oi[0])),
    ):
        extra.extend(
            [series, rolling(series, 5, np.mean), rolling(series, 20, np.mean)]
        )
    valid = np.isfinite(panel).all(axis=1) & (age <= 60)
    return candles, np.column_stack([x, *extra]), risk * np.sqrt(H / 20), valid


@dataclass
class Label:
    fill: np.ndarray
    gross: np.ndarray
    cost: np.ndarray
    waiver: np.ndarray
    duration: np.ndarray


def labels(candles, risk, tick, side, passive, stress=False):
    o, h, l, c = candles.T
    # The final H+1 rows have no complete future path and cannot be traded.
    future = lambda series, k: np.roll(series, -2 - k)
    arrival = future(o, 0)
    if passive:
        distance = np.clip(risk * 0.32, 3, 25)
        raw = c * (1 - side * distance / 1e4)
        entry = side * np.floor(side * raw / tick) * tick
        through = side * (entry - future(l if side > 0 else h, 0))
        fill = (side * (arrival - entry) > 0) & (
            through >= tick * (1 + int(stress)) - 1e-8
        )
    else:
        entry = arrival
        fill = np.ones(len(c), bool)
    fill[-H - 1 :] = False
    # Stops round away from entry. No intrabar ordering assumptions favorable to us.
    stop = np.ceil(entry * risk / 1e4 / tick) * tick
    target = np.ceil(1.6 * entry * risk / 1e4 / tick) * tick
    duration = np.full(len(c), H)
    pnl = side * (future(c, H - 1) - entry)
    done = ~fill
    for k in range(H):
        gap = side * (future(o, k) - entry)
        lose = side * (future(l if side == 1 else h, k) - entry) <= -stop
        win = (side * (future(h if side == 1 else l, k) - entry) >= target) & (
            k > 0 or not passive
        )
        hit = ~done & (lose | win)
        pnl[hit] = np.where(lose, np.minimum(-stop, gap), target)[hit]
        duration[hit] = k + 1
        done |= hit
    gross = pnl / entry * 1e4
    ratio = 1 + side * gross / 1e4
    cost = (2.36 if passive else 6.9) + 6.9 * ratio + 2 * int(stress)
    return Label(fill, gross, cost, 5.9 * ratio, duration)


def masks(valid):
    i = np.arange(len(valid))
    return valid & (i >= 120) & (i % 480 + 2 + H < 480)


def estimate(x, risk, valid, ys):
    train = masks(valid) & (np.arange(len(x)) < TRAIN - 32)
    params = {
        "max_iter": 65,
        "max_leaf_nodes": 9,
        "min_samples_leaf": 120,
        "l2_regularization": 30,
        "learning_rate": 0.05,
        "early_stopping": False,
        "random_state": 21,
    }
    scores = []
    probs = []
    for (_, passive), y in zip(ACTIONS, ys):
        eligible = train & y.fill
        if passive:
            clf = HistGradientBoostingClassifier(**params).fit(x[train], y.fill[train])
            prob = clf.predict_proba(x)[:, 1]
        else:
            prob = np.ones(len(x))
        model = HistGradientBoostingRegressor(**params).fit(
            x[eligible], ((y.gross - y.cost) / risk)[eligible]
        )
        net = model.predict(x) * risk
        scores.append(prob * net)
        probs.append(prob)
    return np.column_stack(scores), np.column_stack(probs)
