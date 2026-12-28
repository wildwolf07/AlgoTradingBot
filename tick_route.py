"""Short-TTL paired entry replay using real public prints, book times and wall receipt."""

import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from micro import book


def route(rows, tick, delay=250000, ttl=3000000):
    quotes = []
    trades = []
    for rx, v in rows:
        if v["type"] == "trades":
            if v["r"] in ("m", "t"):
                trades.append((v["t"], rx, float(v["p"]), 1 if v["r"] == "t" else -1))
            continue
        try:
            b, a = book(v)
        except ValueError:
            continue
        if 0 <= rx - v["lts"] < 1e6 and (not quotes or v["lts"] > quotes[-1][1]):
            quotes.append((rx, v["lts"], b[0, 0], a[0, 0]))
    if len(quotes) < 10:
        return []
    rx, clock, bids, asks = np.array(quotes).T
    last = 0
    log = []
    for i, now in enumerate(rx):
        if now < last:
            continue
        arrival = now + delay
        cancel = arrival + ttl
        j = clock.searchsorted(arrival)
        k = clock.searchsorted(cancel + delay)
        if k >= len(clock):
            break
        last = rx[k] + 1
        if np.diff(clock[i : k + 1]).max() > 1.5e6:
            continue
        # Average over both sides for each clock. They are counterfactual alternatives.
        for d in (1, -1):
            cross = asks if d == 1 else bids
            p = cross[j]
            price = (bids[i] if d == 1 else asks[i]) - d * tick
            if d * (p - price) <= 0:
                log.append((0, 0, 0, 0))
                continue
            # No credit for prints until a post-arrival book has been observed.
            through = any(
                clock[j] < t < cancel
                and heard <= cancel
                and sign == -d
                and d * (price - px) >= tick - 1e-8
                for t, heard, px, sign in trades
            )
            fills = through and (d * (price - cross[j:k]) >= -1e-8).any()
            backup = cross[k]

            def saving(paid, fee, side=d, ref=p):
                return 5.9 - side * 1e4 * (paid / ref - 1) - fee * paid / ref

            passive = saving(price, 2.36)
            missed = saving(backup, 5.9)
            log.append((int(fills), passive if fills else missed, missed, passive))
    return log


def evaluate(path):
    with gzip.open(path, "rt") as f:
        tapes = defaultdict(list)
        for line in f:
            rx, epoch, v = json.loads(line)
            if v["type"] in ("trades", "ob_l2"):
                tapes[v["sy"], epoch].append((rx, v))
    out = {}
    for symbol, tick in [("BTCUSD", 0.5), ("ETHUSD", 0.05)]:
        rows = [
            row
            for (s, _), tape in tapes.items()
            if s == symbol
            for row in route(tape, tick)
        ]
        if not rows:
            continue
        hit, pay, miss, passive = np.array(rows).T
        worst = pay.copy()
        ids = np.flatnonzero(hit)
        ranked = ids[np.argsort((passive - miss)[ids])]
        discard = ranked[len(ids) // 2 :]
        worst[discard] = miss[discard]
        out[symbol] = {
            "times": len(rows) // 2,
            "alternatives": len(rows),
            "fills": int(hit.sum()),
            "saving_bp": pay.mean(),
            "toxic_half_bp": worst.mean(),
            "late_penalty_bp": (pay - (hit == 0) * 1.0).mean(),
        }
    return out


if __name__ == "__main__":
    print(json.dumps({Path(p).name: evaluate(p) for p in sys.argv[1:]}, indent=2))
