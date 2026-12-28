"""Audit reported gates and the exact locally captured feeds."""

import hashlib
import json
from pathlib import Path

from micro import decode, measure
from tick_route import evaluate


def check():
    captures = json.loads(Path("capture_hashes.json").read_text())
    ticks = json.loads(Path("ticks.json").read_text())
    micro = json.loads(Path("micro.json").read_text())
    for name, expected in captures.items():
        path = Path("data") / name
        if not path.exists():
            print(f"No original tape {name}. Cannot reproduce this live capture.")
            continue
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected
        assert evaluate(path) == ticks[name]
        tapes, rejected = decode(path)
        result = {
            "excluded": rejected,
            **{f"{s}-{e}": measure(rows) for (s, e), rows in tapes.items()},
        }
        assert result == micro[name]
        print(f"Confirmed {name}")
    for source in ("study", "sparse"):
        for asset, policies in json.loads(Path(source + ".json").read_text()).items():
            for name, r in policies.items():
                if not isinstance(r, dict) or "fills" not in r:
                    continue
                gates = {
                    "frequency": r["trades_day"] >= 12,
                    "daily_net": r["net_day"] > 0,
                    "stress": r["stress_day"] > 0,
                    "lower_interval": r["interval"][0] > 0,
                    "paired": r["paired_interval"][0] > 0,
                }
                failed = [k for k, passed in gates.items() if not passed]
                print(
                    asset,
                    name,
                    ", ".join(failed)
                    if failed
                    else "Numeric criteria met. Review assumptions.",
                )


if __name__ == "__main__":
    check()
