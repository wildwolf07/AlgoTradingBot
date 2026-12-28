"""Reads Delta's live data into the handful of numbers the bot acts on."""
from __future__ import annotations
import calendar, time
from dataclasses import dataclass, field
from math import sqrt
from .core import implied_vol

YEAR = 365 * 86400


def expiry_ts(sym):
    """Delta options settle at 12:00 UTC (17:30 IST)."""
    return calendar.timegm(time.strptime(sym.rsplit("-", 1)[1] + "12", "%d%m%y%H"))


def f(x, d=0.0):
    try: return float(x)
    except (TypeError, ValueError): return d


@dataclass
class Read:
    spot: float
    spread_bp: float
    imbalance: float          # -1 all sellers .. +1 all buyers, resting depth
    taker: float              # -1 .. +1, aggressive flow in the recent tape
    funding: float
    oi: float
    oi_change_6h: float
    iv: float | None          # ATM, chosen expiry, annualised
    pcr: float | None
    max_pain: float | None
    put_wall: float | None    # strike below spot with the most put OI
    call_wall: float | None
    expiry: int | None
    at: float = field(default_factory=time.time)


def chain_stats(chain, spot, expiry):
    rows = [(x["symbol"][0], f(x["strike_price"]), f(x.get("oi")), f(x.get("mark_price"))) for x in chain if expiry_ts(x["symbol"]) == expiry]
    co = sum(o for c, _, o, _ in rows if c == "C"); po = sum(o for c, _, o, _ in rows if c == "P")
    strikes = sorted({k for _, k, _, _ in rows})
    pain = lambda s: sum(o * max(0, (s - k) if c == "C" else (k - s)) for c, k, o, _ in rows)
    near = lambda cp, lo, hi: max(((o, k) for c, k, o, _ in rows if c == cp and lo <= k <= hi and o > 0), default=(0, None))[1]
    t = max(60, expiry - time.time()) / YEAR
    atm = sorted((abs(k - spot), c, k, m) for c, k, _, m in rows if (k >= spot) == (c == "C"))[:2]
    ivs = [v for v in (implied_vol(c, m, spot, k, t) for _, c, k, m in atm) if v]
    return dict(pcr=po / co if co else None, max_pain=min(strikes, key=pain) if co + po else None,
                put_wall=near("P", spot * .9, spot), call_wall=near("C", spot, spot * 1.1), iv=sum(ivs) / len(ivs) if ivs else None)


async def read(pub, asset, expiry=None, chain=None) -> Read:
    sym = asset + "USD"
    t, b, tr = await pub.ticker(sym), await pub.book(sym), await pub.trades(sym)
    bid, ask = f(b["buy"][0]["price"]), f(b["sell"][0]["price"]); mid = (bid + ask) / 2
    B, A = (sum(f(x["size"]) for x in b[s]) for s in ("buy", "sell"))
    buys = sum(f(x["size"]) for x in tr if x.get("buyer_role") == "taker"); tot = sum(f(x["size"]) for x in tr)
    c = chain_stats(chain, mid, expiry) if chain and expiry else dict(iv=None, pcr=None, max_pain=None, put_wall=None, call_wall=None)
    return Read(spot=mid, spread_bp=(ask - bid) / mid * 1e4, imbalance=(B - A) / (B + A) if B + A else 0, taker=2 * buys / tot - 1 if tot else 0,
                funding=f(t.get("funding_rate")), oi=f(t.get("oi_value_usd")), oi_change_6h=f(t.get("oi_change_usd_6h")), expiry=expiry, **c)
