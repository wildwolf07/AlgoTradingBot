"""Public data only. Timestamps are UTC opening seconds."""

import json
import time
from pathlib import Path

import requests

PUBLIC = "https://api.india.delta.exchange"
DEMO = "https://cdn-ind.testnet.deltaex.org"
DAY = 86400


def read(host, path, **params):
    r = requests.get(host + "/v2/" + path, params=params, timeout=10)
    r.raise_for_status()
    result = r.json()
    if not result.get("success"):
        raise ValueError(result.get("error"))
    return result["result"]


def candles(symbol, start, end):
    bars = read(
        PUBLIC, "history/candles", resolution="1m", symbol=symbol, start=start, end=end
    )
    bars = sorted(
        (b for b in bars if start <= b["time"] < end), key=lambda b: b["time"]
    )
    if [b["time"] for b in bars] != list(range(start, end, 60)):
        raise ValueError(
            f"{symbol}: missing or duplicate data at {start}, got {len(bars)}"
        )
    return bars


def history(symbol, days=90, end=1798416000):
    Path("data").mkdir(exist_ok=True)
    rows = []
    for t in range(end - days * DAY, end, 2 * DAY):
        until = min(end, t + 2 * DAY)
        path = Path(f"data/{symbol}-{t}-{until}.json")
        if not path.exists():
            for i in range(4):
                try:
                    bars = candles(symbol, t, until)
                    path.write_text(json.dumps(bars))
                    break
                except (requests.RequestException, ValueError):
                    if i == 3:
                        raise
                    time.sleep(1 + i)
        rows.extend(json.loads(path.read_text()))
    return rows


if __name__ == "__main__":
    for asset in ["ETHUSD", "BTCUSD"]:
        print(asset, len(history(asset)), flush=True)
