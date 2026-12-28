"""Public Binance USD-M depth buckets and aggressor flow, aligned to Delta UTC minutes."""

import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

import numpy as np
import polars as pl
import requests

from market import DAY, history

FIRST = date(2026, 4, 2)
END = 1782864000  # July 1
ROOT = Path("data/panel")
ASSETS = ["BTCUSD", "ETHUSD"]


def raw(symbol, day, kind):
    name = symbol + "T"
    folder, suffix = (
        ("klines/" + name + "/1m", "1m")
        if kind == "flow"
        else ("bookDepth/" + name, "bookDepth")
    )
    url = f"https://data.binance.vision/data/futures/um/daily/{folder}/{name}-{suffix}-{day}.zip"
    for i in range(4):
        try:
            response = requests.get(url, timeout=25)
            response.raise_for_status()
            with zipfile.ZipFile(BytesIO(response.content)) as z:
                return pl.read_csv(z.read(z.namelist()[0]), infer_schema_length=3000)
        except (requests.RequestException, zipfile.BadZipFile):
            if i == 3:
                raise
            time.sleep(1 + i)


def panel(key):
    symbol, i = key
    day = FIRST + timedelta(days=i)
    file = ROOT / f"{symbol}-{day}.npy"
    if file.exists():
        return
    flow = raw(symbol, day, "flow")
    book = raw(symbol, day, "depth")
    # Compare depth at 20 and 100 bp, not individual price levels.
    t0 = END - (90 - i) * DAY
    minutes = t0 + np.arange(1440) * 60
    if not np.array_equal(flow["open_time"].to_numpy() // 1000, minutes):
        raise ValueError(f"flow timestamps: {day} {symbol}")
    ts = book["timestamp"].str.to_datetime().dt.epoch("s").to_numpy()
    depth = []
    for band in [-0.2, 0.2, -1.0, 1.0]:
        mask = book["percentage"].to_numpy() == band
        clock = ts[mask]
        values = book["depth"].to_numpy()[mask]
        order = np.argsort(clock)
        clock = clock[order]
        idx = clock.searchsorted(minutes + 60) - 1
        age = minutes + 60 - clock[idx]
        depth.extend(
            [
                np.where((idx >= 0) & (age <= 60), values[order[idx]], np.nan),
                np.where(idx >= 0, age, np.nan),
            ]
        )
    arr = np.column_stack(
        [
            minutes,
            flow["close"],
            flow["volume"],
            flow["taker_buy_volume"],
            flow["count"],
            *depth,
        ]
    )
    np.save(file, arr)


def download():
    ROOT.mkdir(exist_ok=True, parents=True)
    with ThreadPoolExecutor(5) as pool:
        work = [pool.submit(panel, (s, i)) for i in range(90) for s in ASSETS]
        futures = [pool.submit(history, s, 90, END) for s in ASSETS]
        for job in work + futures:
            job.result()


if __name__ == "__main__":
    download()
