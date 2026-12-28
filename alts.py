"""Preserve holes explicitly for sparse altcoin contracts. No fill-forward."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

from archive import END, ROOT, panel
from market import DAY, PUBLIC, read

ALTS = {"ZECUSD": 0.01, "HYPEUSD": 0.001}


def sparse(symbol, i):
    t = END - (90 - i) * DAY
    path = ROOT / f"{symbol}-{t}.json"
    if path.exists():
        return
    for retry in range(4):
        try:
            bars = read(
                PUBLIC,
                "history/candles",
                resolution="1m",
                symbol=symbol,
                start=t,
                end=t + 2 * DAY,
            )
            bars = [r for r in bars if t <= r["time"] < t + 2 * DAY]
            if len({r["time"] for r in bars}) != len(bars):
                raise ValueError("Duplicate")
            path.write_text(json.dumps(bars))
            return
        except (ValueError, OSError):
            if retry == 3:
                raise
            time.sleep(2 + retry)


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(5) as pool:
        jobs = []
        for i in range(90):
            for asset in ALTS:
                jobs.append(pool.submit(panel, (asset, i)))
                if i % 2 == 0:
                    for prefix in ["", "MARK:", "OI:"]:
                        jobs.append(pool.submit(sparse, prefix + asset, i))
        for j in jobs:
            j.result()
