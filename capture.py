"""Collect timestamped snapshots for future execution studies, without placing orders."""

import argparse
import json
import time
from pathlib import Path

from market import PUBLIC, read


def sample(symbol):
    start = time.time_ns() // 1000
    book = read(PUBLIC, "l2orderbook/" + symbol)
    trades = read(PUBLIC, "trades/" + symbol)
    ticker = read(PUBLIC, "tickers/" + symbol)
    received = time.time_ns() // 1000
    bid, ask = (float(book[k][0]["price"]) for k in ("buy", "sell"))
    b, a = (sum(float(i["size"]) for i in book[k][:5]) for k in ("buy", "sell"))
    flow = sum(
        float(i["size"]) * (1 if i["buyer_role"] == "taker" else -1) for i in trades
    )
    volume = sum(float(i["size"]) for i in trades)
    times = [
        book["last_updated_at"],
        ticker["timestamp"],
        max(i["timestamp"] for i in trades),
    ]
    if not (
        0 < bid <= ask
        and b + a > 0
        and volume > 0
        and all(-2e6 <= received - t <= 20e6 for t in times)
    ):
        raise ValueError("Stale, crossed or empty snapshot")
    return {
        "symbol": symbol,
        "started_us": start,
        "available_us": received,
        "source_us": times,
        "bid": bid,
        "ask": ask,
        "depth_imbalance": (b - a) / (b + a),
        "taker_imbalance": flow / volume,
        "oi_contracts": ticker["oi_contracts"],
        "funding": ticker["funding_rate"],
        "buy": book["buy"][:5],
        "sell": book["sell"][:5],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=1)
    args = parser.parse_args()
    Path("data").mkdir(exist_ok=True)
    with open("data/forward.jsonl", "a") as f:
        for i in range(args.samples):
            if i:
                time.sleep(5)
            for symbol in ["BTCUSD", "ETHUSD"]:
                row = sample(symbol)
                print(json.dumps(row), file=f, flush=True)
                print(symbol, row["available_us"], row["bid"], row["ask"])
