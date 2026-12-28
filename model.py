"""All returns in basis points. Row i is known after minute i closes."""

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from sklearn.ensemble import HistGradientBoostingRegressor

H = 20
WARM = 120
COST = 13.8
OFFER = 7.9


def rolling(x, k, fn):
    return np.r_[np.zeros(k - 1), fn(sliding_window_view(x, k), axis=1)]


def features(rows):
    c, h, l, v = (
        np.array([float(b[k]) for b in rows])
        for k in ["close", "high", "low", "volume"]
    )
    r = np.diff(np.log(c), prepend=np.log(c[0])) * 10000
    x = []
    for k in (1, 3, 10, 30, 120):
        x.extend(
            [
                rolling(r, k, np.sum),
                rolling(abs(r), k, np.mean),
                rolling((h - l) / c * 10000, k, np.mean),
            ]
        )
    for k in (10, 60):
        lo, hi = rolling(l, k, np.min), rolling(h, k, np.max)
        x.extend(
            [
                (c - lo) / np.maximum(hi - lo, 1e-7),
                np.log1p(v) - np.log1p(rolling(v, k, np.mean)),
            ]
        )
    m = np.array([b["time"] // 60 % 1440 for b in rows])
    x.extend([np.sin(m * np.pi / 720), np.cos(m * np.pi / 720)])
    risk = np.clip(rolling(r, 30, np.std) * np.sqrt(H), 15, 100)
    return np.column_stack(x), risk


def outcomes(rows, risk):
    o, h, l, c = (
        np.array([float(b[k]) for b in rows]) for k in ["open", "high", "low", "close"]
    )
    n = len(c) - H - 1
    entry = o[2 : 2 + n]
    y = np.zeros((len(c), 2))
    duration = np.full(y.shape, H, int)
    for j, d in enumerate([1, -1]):
        done = np.zeros(n, bool)
        for k in range(H):

            def move(series, d=d, k=k):
                return d * (series[k + 2 : k + 2 + n] / entry - 1) * 10000

            gap = move(o)
            stop = move(l if d == 1 else h) <= -risk[:n]
            target = move(h if d == 1 else l) >= 1.6 * risk[:n]
            hit = ~done & (stop | target | (k == H - 1))
            pay = np.where(
                stop,
                np.minimum(gap, -risk[:n]),
                np.where(target, 1.6 * risk[:n], move(c)),
            )
            y[:n, j][hit] = pay[hit]
            duration[:n, j][hit] = k + 1
            done |= hit
    return y, duration


def fit(x, y, risk, end):
    s = slice(WARM, end - H - 1, 3)
    return [
        HistGradientBoostingRegressor(
            max_iter=90,
            max_leaf_nodes=12,
            learning_rate=0.06,
            l2_regularization=20,
            min_samples_leaf=100,
            early_stopping=False,
            random_state=42,
        ).fit(x[s], target[s] / risk[s])
        for target in y.T
    ]


def predict(models, x, risk):
    return np.column_stack([m.predict(x) for m in models]) * risk[:, None]
