"""Download hourly mark prices of expired daily options (final 49 hours of life).

For each 12:00 UTC expiry we request the out-of-the-money strikes on a lattice
around spot 48h before expiry. Strikes that were never listed return nothing.
Usage: fetch_options.py BTC|ETH|XAUT requests_per_second
"""
import asyncio, sys, time
from pathlib import Path
import httpx, pandas as pd

BASE = "https://api.india.delta.exchange"
OUT = Path(__file__).resolve().parents[1] / "data"
H = 3600

def lattice(asset, s):
    if asset == "BTC":
        step, width = 1000, 0.08
    elif asset == "ETH":
        step, width = (20 if s < 2200 else 50), 0.11
    else:
        step, width = 20, 0.04
    k = int(s * (1 - width) // step + 1) * step
    while k < s * (1 + width):
        yield ("P" if k < s else "C"), k
        k += step

async def main(asset, rps):
    px = pd.read_parquet(OUT / f"{asset}USD_1m.parquet").set_index("time").close
    day0 = (int(px.index[0]) // 86400 + 3) * 86400 + 12 * H
    jobs = []
    for exp in range(day0, int(px.index[-1]), 86400):
        ref = px.asof(exp - 48 * H)
        tag = time.strftime("%d%m%y", time.gmtime(exp))
        jobs += [(exp, cp, k, f"MARK:{cp}-{asset}-{k}-{tag}") for cp, k in lattice(asset, ref)]
    print(asset, "requests", len(jobs), flush=True)
    rows, failed, t0, it = [], [], time.time(), iter(enumerate(jobs))
    async with httpx.AsyncClient(base_url=BASE, timeout=30) as c:
        async def worker():
            for i, (exp, cp, k, sym) in it:
                await asyncio.sleep(max(0, t0 + i / rps - time.time()))
                for attempt in range(7):
                    try:
                        r = await c.get("/v2/history/candles", params=dict(
                            symbol=sym, resolution="1h", start=exp - 49 * H, end=exp))
                        if r.status_code == 200:
                            rows.extend((exp, cp, k, x["time"], x["open"], x["close"])
                                        for x in r.json().get("result") or [])
                            break
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(2 ** attempt)
                else:
                    failed.append(sym)
                if i % 2000 == 0:
                    print(asset, i, len(rows), "failed", len(failed), flush=True)
        await asyncio.gather(*[worker() for _ in range(16)])
    df = pd.DataFrame(rows, columns=["expiry", "cp", "strike", "time", "open", "close"])
    df.to_parquet(OUT / f"{asset}_options_1h.parquet")
    print(asset, "DONE rows", len(df), "expiries", df.expiry.nunique(), "failed", len(failed), flush=True)

asyncio.run(main(sys.argv[1], float(sys.argv[2])))
