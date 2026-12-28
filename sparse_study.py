"""Stress test for sparse Delta instruments. Mark prices are proxies, never fills."""

import json
from datetime import timedelta
from pathlib import Path

import numpy as np
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
)

from alts import ALTS
from archive import END, FIRST, ROOT
from execution import TEST, TRAIN, D, Label, masks
from market import DAY
from model import rolling
from study import replay, report


def tape(symbol):
    out = np.full((90 * D, 5), np.nan)
    for i in range(0, 90, 2):
        start = END - (90 - i) * DAY
        rows = json.loads((ROOT / f"{symbol}-{start}.json").read_text())
        for r in rows:
            idx = (r["time"] - (END - 90 * DAY)) // 60
            out[idx] = [r[k] for k in ("open", "high", "low", "close", "volume")]
    return out


def dataset(asset):
    trades = tape(asset)
    mark = tape("MARK:" + asset)
    oi = tape("OI:" + asset)[:, 3]
    panels = np.vstack(
        [np.load(ROOT / f"{asset}-{FIRST + timedelta(days=i)}.npy") for i in range(90)]
    )
    _, px, vol, buy, count, b, age, a, _, wb, _, wa, _ = panels.T
    c = mark[:, 3]
    v = trades[:, 4]
    ret = 1e4 * np.diff(np.log(c), prepend=np.log(c[0]))
    risk = np.clip(rolling(ret, 30, np.std) * np.sqrt(10), 20, 120)
    common = [
        risk,
        age,
        np.log1p(vol),
        np.log1p(count),
        np.log1p(v),
        rolling((v > 0) * 1.0, 10, np.mean),
        np.log1p(a + b),
        np.log1p(wb + wa),
        np.diff(oi, prepend=oi[0]),
    ]
    signed = []
    for z in [
        ret,
        1e4 * np.log(c / px),
        1e4 * np.log(trades[:, 3] / c),
        (b - a) / (a + b),
        (wb - wa) / (wb + wa),
        (2 * buy - vol) / np.maximum(vol, 1e-9),
    ]:
        signed.extend([z, rolling(z, 4, np.mean), rolling(z, 15, np.mean)])
    x = np.vstack([np.column_stack(common + [d * z for z in signed]) for d in (1, -1)])
    valid = masks(
        (v > 0) & np.isfinite(c) & np.isfinite(risk) & np.isfinite(panels).all(axis=1)
    )
    return trades, mark, risk, x, valid


def proxy(t, m, risk, tick, d, stress):
    # Require the print AND independent mark to penetrate the posted level.
    def at(x, k):
        return np.roll(x, -2 - k)

    barrier = m[:, 3] * (1 - d * np.clip(0.4 * risk, 6, 40) / 1e4)
    entry = d * np.floor(d * barrier / tick) * tick
    col = 2 if d > 0 else 1
    fill = (d * (at(m[:, 0], 0) - entry) > 0) & (at(t[:, 4], 0) > 0)
    for x in (t, m):
        fill &= d * (entry - at(x[:, col], 0)) >= tick * (1 + int(stress)) - 1e-9
    stop = np.ceil(1.5 * risk * entry / 1e4 / tick) * tick
    duration = np.full(len(t), 10)
    done = ~fill
    pnl = np.zeros(len(t))
    thin = np.zeros(len(t), bool)
    for k in range(10):
        # Missing mark after entry is charged a double stop, never erased.
        bad = ~np.isfinite(at(m[:, col], k))
        breach = d * (at(m[:, col], k) - entry) <= -stop
        hit = ~done & (bad | breach | (k == 9))
        mark_move = d * (at(m[:, 3], k) - entry)
        print_move = d * (at(t[:, 3], k) - entry)
        no_trade = ~(at(t[:, 4], k) > 0)
        pay = np.where(no_trade, mark_move, np.minimum(print_move, mark_move))
        gap = d * (at(m[:, 0], k) - entry)
        pay = np.where(breach, np.minimum(-stop, gap), pay)
        pnl[hit] = np.where(bad, -2 * stop, pay)[hit]
        duration[hit] = k + 1
        thin[hit] = no_trade[hit]
        done |= hit
    gross = pnl / entry * 1e4
    ratio = 1 + d * gross / 1e4
    return Label(
        fill,
        gross,
        2.36 + 5.9 * ratio + 5 + thin * 10 + 5 * int(stress),
        5.9 * ratio,
        duration,
    )


def run(asset, tick):
    t, m, r, x, valid = dataset(asset)
    ys = [proxy(t, m, r, tick, d, False) for d in [1, -1]]
    stress = [proxy(t, m, r, tick, d, True) for d in [1, -1]]
    train = np.tile(valid & (np.arange(len(t)) < TRAIN - 32), 2)
    fill = np.concatenate([z.fill for z in ys])
    reward = np.concatenate([(z.gross - z.cost) / r for z in ys])
    params = {
        "max_iter": 70,
        "max_leaf_nodes": 8,
        "min_samples_leaf": 80,
        "l2_regularization": 30,
        "learning_rate": 0.05,
        "early_stopping": False,
        "random_state": 91,
    }
    prob = (
        HistGradientBoostingClassifier(**params)
        .fit(x[train], fill[train])
        .predict_proba(x)[:, 1]
    )
    fit = train & fill
    value = HistGradientBoostingRegressor(**params).fit(x[fit], reward[fit]).predict(
        x
    ) * np.tile(r, 2)
    scores = (value * prob).reshape(2, -1).T
    out = {
        "missing_or_zero_print_fraction": float(np.mean(~(t[:, 4] > 0))),
        "training_fills": int(fit.sum()),
    }
    for name, threshold in [("strict", 0.0), ("active", -np.inf)]:
        daily, matched, log = replay(scores, valid, ys, TEST, len(t), threshold)
        out[name] = report((daily, matched, log))
        out[name]["passive_fills"] = out[name]["fills"]
        out[name]["stress_day"] = replay(
            scores, valid, stress, TEST, len(t), threshold
        )[0].mean()
        out[name]["validation_day"] = replay(scores, valid, ys, TRAIN, TEST, threshold)[
            0
        ].mean()
    return out


if __name__ == "__main__":
    data = {s: run(s, tick) for s, tick in ALTS.items()}
    Path("sparse.json").write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    print(data)
