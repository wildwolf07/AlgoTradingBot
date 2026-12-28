"""Download 1-minute perp candles (plus OI and funding) from Delta's public API."""
import asyncio, sys, time
from pathlib import Path
import httpx, pandas as pd

BASE = "https://api.india.delta.exchange"
OUT = Path(__file__).resolve().parents[1] / "data"
STEP = {"1m": 60, "5m": 300, "1h": 3600}

async def get(client, sem, sym, res, start, end):
    for attempt in range(8):
        async with sem:
            try:
                r = await client.get("/v2/history/candles", params=dict(
                    symbol=sym, resolution=res, start=start, end=end))
                if r.status_code == 200:
                    return r.json().get("result") or []
            except httpx.HTTPError:
                pass
        await asyncio.sleep(2 ** attempt)
    raise RuntimeError(f"failed after retries: {sym} {res} {start}")

async def series(client, sem, sym, res, start, end, chunk=2000):
    width = STEP[res] * chunk
    parts = await asyncio.gather(*[get(client, sem, sym, res, s, min(s + width - 1, end))
                                   for s in range(start, end, width)])
    rows = [x for p in parts for x in p]
    if not rows:
        print(sym, res, "NO DATA"); return
    df = pd.DataFrame(rows).drop_duplicates("time").sort_values("time").reset_index(drop=True)
    df.to_parquet(OUT / f"{sym.replace(':', '_')}_{res}.parquet")
    print(sym, res, len(df), pd.to_datetime(df.time.iloc[0], unit="s"),
          pd.to_datetime(df.time.iloc[-1], unit="s"), flush=True)

async def main():
    now = int(time.time()) // 60 * 60
    first = {"BTCUSD": 1703808000, "ETHUSD": 1707177600, "XAUTUSD": 1776384000}
    sem = asyncio.Semaphore(12)
    async with httpx.AsyncClient(base_url=BASE, timeout=30) as c:
        for s, t0 in first.items():
            await asyncio.gather(series(c, sem, s, "1m", t0, now),
                                 series(c, sem, "OI:" + s, "1h", t0, now),
                                 series(c, sem, "FUNDING:" + s, "1h", t0, now))
asyncio.run(main())
