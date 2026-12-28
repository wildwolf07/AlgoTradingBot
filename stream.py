"""Bounded public tick capture. New socket per reconnect, receipt clock in microseconds."""

import argparse
import gzip
import json
import ssl
import time
from pathlib import Path

import certifi
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

WS = "wss://public-socket.india.delta.exchange"


def record(seconds):
    path = Path("data") / f"book-{time.time_ns()}.jsonl.gz"
    path.parent.mkdir(exist_ok=True)
    print(path, flush=True)
    deadline = time.monotonic() + seconds
    channels = [
        {"name": name, "symbols": ["BTCUSD", "ETHUSD", "ZECUSD", "HYPEUSD"]}
        for name in ["ob_l2", "trades"]
    ]
    with gzip.open(path, "wt", compresslevel=2) as f:
        epoch = 0
        while time.monotonic() < deadline:
            try:
                with connect(
                    WS,
                    open_timeout=8,
                    ssl=ssl.create_default_context(cafile=certifi.where()),
                ) as ws:
                    epoch += 1
                    ws.send(
                        json.dumps(
                            {"type": "subscribe", "payload": {"channels": channels}}
                        )
                    )
                    n = 0
                    while time.monotonic() < deadline:
                        msg = ws.recv(timeout=12)
                        now = time.time_ns() // 1000
                        data = json.loads(msg)
                        if n == 0:
                            print(str(data)[:290], flush=True)
                        print(
                            json.dumps([now, epoch, data], separators=(",", ":")),
                            file=f,
                        )
                        n += 1
                        if n % 100 == 0:
                            f.flush()
            except (OSError, ValueError, ConnectionClosed) as err:
                print(err, flush=True)
                time.sleep(3)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=int, default=600)
    record(p.parse_args().seconds)
