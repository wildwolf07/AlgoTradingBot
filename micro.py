"""Receipt-time Delta Level 2 measurements and latency-aware, executable quote markouts."""

import gzip
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def book(v):
    bids, asks = (np.array(v[k], dtype=float) for k in ("b", "a"))
    if min(len(bids), len(asks)) < 15 or not np.isfinite([bids, asks]).all():
        raise ValueError("Incomplete book")
    if not (
        (bids > 0).all()
        and (asks > 0).all()
        and (np.diff(bids[:, 0]) < 0).all()
        and (np.diff(asks[:, 0]) > 0).all()
        and bids[0, 0] < asks[0, 0]
    ):
        raise ValueError("Invalid book ordering")
    return bids, asks


def vwap(levels, size):
    if size <= 0 or levels[:, 1].sum() < size:
        raise ValueError("Insufficient displayed liquidity")
    fills = np.clip(size - np.r_[0, np.cumsum(levels[:-1, 1])], 0, levels[:, 1])
    return float(fills @ levels[:, 0] / size)


def ofi(now, prev):
    # When the bid improves, count its new size. When it worsens, remove old size.
    total = 0
    for sign, current, old in zip([1, -1], now, prev):
        change = sign * (current[:, 0] - old[:, 0])
        total += sign * (current[:, 1] * (change >= 0) - old[:, 1] * (change <= 0))
    return total


def describe(current, prev, flow):
    b, a = current
    size = b[:, 1] + a[:, 1]
    diff = b[:, 1] - a[:, 1]
    mid = (a[0, 0] + b[0, 0]) / 2
    spread = (a[0, 0] - b[0, 0]) / mid * 1e4
    imbalance = diff[0] / size[0]
    features = [spread, imbalance, spread * imbalance / 2]
    delta = ofi(current, prev)
    for low, high in ((0, 1), (1, 5), (5, 15)):
        zone = slice(low, high)
        total = size[zone].sum()
        features.extend(
            [diff[zone].sum() / total, delta[zone].sum() / total, np.log1p(total)]
        )
    features.extend(
        [sum(flow) / (sum(map(abs, flow)) or 1), np.log1p(sum(map(abs, flow)))]
    )
    return features


def decode(path):
    tapes = defaultdict(list)
    states = {}
    flows = defaultdict(deque)
    rejected = 0
    with gzip.open(path, "rt") as f:
        for line in f:
            rx, epoch, v = json.loads(line)
            if v["type"] not in ("ob_l2", "trades"):
                continue
            key = (v["sy"], epoch)
            q = flows[key]
            while q and rx - q[0][0] > 3e6:
                q.popleft()
            if v["type"] == "trades":
                if v["r"] in ("t", "m") and 0 <= rx - v["t"] <= 3e6:
                    q.append((rx, float(v["s"]) * (1 if v["r"] == "t" else -1)))
                continue
            last = states.get(key)
            if not 0 <= rx - v["lts"] <= 1e6 or (
                last and (rx <= last[0] or v["lts"] < last[1])
            ):
                rejected += 1
                continue
            try:
                cur = book(v)
            except ValueError:
                rejected += 1
                continue
            states[key] = (rx, v["lts"], cur)
            if not last or rx - last[0] > 1e6:
                continue
            x = describe(cur, last[2], [s for _, s in q])
            tapes[key].append([rx, v["lts"], vwap(cur[0], 1), vwap(cur[1], 1), *x])
    return tapes, rejected


def measure(rows, horizon=5):
    z = np.array(rows)
    rx, exchange, bid, ask = z[:, :4].T
    x = z[:, 4:]
    mid = (bid + ask) / 2
    # First book whose exchange timestamp is after simulated order arrival.
    entry = exchange.searchsorted(rx + 250000)
    exit_ = exchange.searchsorted(rx + (horizon + 0.25) * 1e6)
    ok = (exit_ < len(z)) & (entry < exit_)
    i = np.flatnonzero(ok)
    i = i[
        (rx[entry[i]] - rx[i] < 1.5e6) & (rx[exit_[i]] - rx[i] < (horizon + 1.5) * 1e6)
    ]
    e, k = entry[i], exit_[i]
    if len(i) < 80:
        return {"insufficient": len(i)}
    split = rx[len(rx) // 2]
    train = rx[k] < split
    test = rx[i] >= split
    if train.sum() < 30 or test.sum() < 30:
        return {"insufficient": len(i)}
    y = (mid[k] / mid[e] - 1) * 1e4
    model = make_pipeline(StandardScaler(), Ridge(alpha=100))
    model.fit(x[i[train]], y[train])
    forecast = model.predict(x[i[test]])
    side = np.where(forecast > 0, 1, -1)
    g = y[test]
    # Dollar fees on both actual execution prices. Bid-ask crossing already included.
    a, b = e[test], k[test]
    enter = np.where(side > 0, ask[a], bid[a])
    close = np.where(side > 0, bid[b], ask[b])
    gross = 1e4 * side * (close / enter - 1)
    net = gross - 5.9 * (1 + close / enter) - 2
    keep = []
    next_rx = 0
    for j, t in enumerate(rx[i[test]]):
        if t >= next_rx:
            keep.append(j)
            next_rx = rx[b[j]] + 1
    moving = g != 0
    return {
        "books": len(rx),
        "seconds": (rx[-1] - rx[0]) / 1e6,
        "latency_ms": np.percentile((rx - exchange) / 1e3, [50, 95]).tolist(),
        "spread_bp": np.percentile(x[:, 0], [50, 95]).tolist(),
        "train": int(train.sum()),
        "test": int(test.sum()),
        "sign_nonflat": float((side[moving] * g[moving] > 0).mean())
        if moving.any()
        else None,
        "imbalance_sign": float((x[i[test], 1][moving] * g[moving] > 0).mean())
        if moving.any()
        else None,
        "nonoverlap": len(keep),
        "mid_bp": (side * g)[keep].mean(),
        "executable_bp": gross[keep].mean(),
        "full_net_bp": net[keep].mean(),
        "waiver_net_bp": (gross[keep] - 7.9).mean(),
        "signals_clearing_full_cost": int((abs(forecast) > 13.8 + x[i[test], 0]).sum()),
    }


if __name__ == "__main__":
    result = {}
    for file in sys.argv[1:]:
        tapes, rejected = decode(file)
        result[Path(file).name] = {
            "excluded": rejected,
            **{f"{s}-{e}": measure(rows) for (s, e), rows in tapes.items()},
        }
    print(json.dumps(result, indent=2, allow_nan=False))
