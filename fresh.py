"""Price anchoring study. Positive means lower cost than an immediate taker order."""

import json
from pathlib import Path

import numpy as np

from market import history
from routing import ci


def saving(side, p, limit, backup, filled, penalty):
    paid = np.where(filled, limit, backup)
    fee = np.where(filled, 2.36, 6.9 + penalty)
    return 6.9 - (1e4 * side * (paid / p - 1) + fee * paid / p)


def run(asset, tick):
    rows = history(asset, 31, 1767225600)
    before = history(asset, 1, 1764547200)
    clock = np.array([r["time"] for r in before[-30:] + rows])
    if not np.all(np.diff(clock) == 60):
        raise ValueError("Bad clock")
    o, h, l = np.array([[r[k] for k in ("open", "high", "low")] for r in rows]).T
    i = np.arange(5, len(rows), 20)
    side = np.repeat(
        np.random.default_rng(451).choice([-1, 1], len(i) // 2), 2
    ) * np.tile([1, -1], len(i) // 2)
    p = o[i]
    limit = (np.floor(side * p / tick + 1e-7) - 1) * tick * side
    through = side * (limit - np.where(side > 0, l[i], h[i])) / tick
    backup = o[i + 1]
    ok = through >= 2 - 1e-7
    benefit = saving(side, p, limit, backup, ok, 1) - saving(
        side, p, limit, backup, False, 1
    )
    ids = np.flatnonzero(ok)
    worst = ok.copy()
    worst[ids[np.argsort(benefit[ids])[len(ids) // 2 :]]] = False
    cases = {
        "base": through >= 1 - 1e-7,
        "random_loss": ok & (np.random.default_rng(641).random(len(i)) > 0.5),
        "toxic_loss": worst,
    }
    out = {}
    for name, fill in cases.items():
        val = saving(side, p, limit, backup, fill, int(name != "base"))
        out[name] = {
            "orders": len(i),
            "passive": int(fill.sum()),
            "saving_bp": val.mean(),
            "interval": ci(val),
            "shortfall_bp": 6.9 - val.mean(),
            "miss_bp": val[~fill].mean(),
            "negative_days": int((val.reshape(-1, 72).mean(axis=1) < 0).sum()),
        }
    return out


if __name__ == "__main__":
    results = {s: run(s, t) for s, t in [("BTCUSD", 0.5), ("ETHUSD", 0.05)]}
    print(results)
    Path("fresh.json").write_text(json.dumps(results, indent=2) + "\n")
