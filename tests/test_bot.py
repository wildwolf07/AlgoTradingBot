"""Drives the real Bot against a scripted exchange: breakout, partial protection, loss stop."""
import asyncio, time
import pytest
import keel.bot as B
from keel.bot import Bot, Config
from keel.core import bs, worst_case
from keel.exchange import ApiError, PaperBroker

EXP = (int(time.time()) // 86400 + 2) * 86400 + 43200
TAG = time.strftime("%d%m%y", time.gmtime(EXP))

class World:
    """Public API stand-in whose price we control."""
    def __init__(self, s=50_000.0): self.s, self.no_calls, self.fail = s, False, 0
    def opt(self, sym):
        cp, _, k, _ = sym.split("-"); return cp, float(k), bs(cp, self.s, float(k), max(0, EXP - time.time()) / (365 * 86400), .5)
    async def ticker(self, sym):
        if self.fail: self.fail -= 1; raise ApiError(503, {"error": {"code": "down"}})
        if sym == "BTCUSD": m, h = self.s, .5
        else: m = self.opt(sym)[2]; h = max(.1, .01 * m)
        return {"symbol": sym, "mark_price": m, "spot_price": self.s, "funding_rate": .01, "oi_value_usd": 1, "quotes": {"best_bid": max(.1, m - h), "best_ask": m + h}}
    async def product(self, sym): return {"id": 1, "contract_value": ".001", "tick_size": ".1" if sym != "BTCUSD" else ".5", "maker_commission_rate": ".0002", "taker_commission_rate": ".0005" if sym == "BTCUSD" else ".0001"}
    async def book(self, sym, depth=20): return {"buy": [{"price": self.s - .5, "size": 9}], "sell": [{"price": self.s + .5, "size": 5}]}
    async def trades(self, sym): return [{"size": 3, "buyer_role": "taker"}]
    async def chain(self, a):
        out = []
        for k in range(42_000, 58_001, 200):
            for cp in "PC":
                y = f"{cp}-BTC-{k}-{TAG}"; t = await self.ticker(y); out.append(t | {"strike_price": k, "oi": k % 7 + 1})
        return out

class Fc:
    async def daily_vol(self, pub): return .02, .018, True

@pytest.fixture
def make(monkeypatch):
    monkeypatch.setattr(B, "TICK", .005); monkeypatch.setattr(B, "Forecaster", lambda a: Fc())
    real = asyncio.sleep; monkeypatch.setattr(B.asyncio, "sleep", lambda t: real(min(t, .005)))
    def f(world, **kw): return Bot(Config("BTC", 10_000, 400, 3, **kw), PaperBroker(world, 1e5), world, world)
    return f

async def until(cond, task, n=600):
    for _ in range(n):
        if cond(): return
        assert not task.done(), "bot ended early"
        await asyncio.sleep(.01)
    raise AssertionError("condition never met")

def flat(b): return not [p for p in b.br.pos.values() if p] and not b.br.orders

def test_grid_cycles_then_breakout_keeps_loss_inside_limit(make):
    async def go():
        w = World(); b = make(w); t = asyncio.create_task(b.run()); await until(lambda: b.state == "trading", t)
        g = b.grid; assert b.worst >= -400
        w.s = g.center - 1.1 * g.step; await until(lambda: b.level == -1, t)
        w.s = g.center + .1 * g.step; await until(lambda: b.level == 0, t); assert b.fut == 0 and b.grid_fills == 2
        for k in range(1, 30):
            w.s = g.center - k * .3 * g.step; await real_pause()
        await until(lambda: b.breakouts >= 1, t); assert min(e for _, e in b.curve) >= -400
        w.s *= .85; await real_pause(20); assert b.equity() >= -400      # crash after the breakout
        w.s = g.center; await real_pause(20); assert b.equity() >= -400    # full snap-back
        b.stop_flag = True; await asyncio.wait_for(t, 10)
        assert b.state == "done" and flat(b), b.feed[-3:]
        assert abs(b.summary["net"] - (b.br.bal - 1e5) - futures_cash(b)) < 3
    asyncio.run(go())

async def real_pause(n=6):
    for _ in range(n): await asyncio.sleep(.01)

def futures_cash(b):
    """Paper balance books option cash and base fees; add futures P&L and subtract the GST part."""
    f = sum((1 if x["side"] == "sell" else -1) * float(x["size"]) * .001 * float(x["price"]) for x in b.br.done if x["product_symbol"] == "BTCUSD")
    return f - sum(float(x["commission"]) for x in b.br.done) * (1 - 1 / 1.18)

def test_missing_protection_shrinks_grid(make):
    async def go():
        w = World(); b = make(w); real = b.br.place
        async def half(sym, side, size, cid, **kw):
            if sym.startswith("C-"): return await real(sym, side, 1, cid, **kw) if b.optpos.get(sym, 0) < 4 else await real(sym, side, size, cid, price=.1)
            return await real(sym, side, size, cid, **kw)
        b.br.place = half; t = asyncio.create_task(b.run())
        await until(lambda: b.state == "trading" or t.done(), t); await real_pause()
        if b.grid: assert worst_case(b.grid, b.legs)[0] >= -400
        assert any("sized to the protection" in x["text"] for x in b.feed)
        b.stop_flag = True; await asyncio.wait_for(t, 10); assert flat(b)
    asyncio.run(go())

def test_exchange_cancel_is_not_a_fill(make):
    async def go():
        w = World(); b = make(w); t = asyncio.create_task(b.run()); await until(lambda: b.state == "trading", t); await real_pause()
        o = b.orders[("buy", -1)]; b.br.orders.pop(o["id"]); await until(lambda: any("cancelled" in x["text"] for x in b.feed), t)
        assert b.level == 0 and b.fut == 0; await until(lambda: ("buy", -1) in b.orders, t)
        b.stop_flag = True; await asyncio.wait_for(t, 10); assert flat(b)
    asyncio.run(go())

def test_survives_api_outage(make):
    async def go():
        w = World(); b = make(w); t = asyncio.create_task(b.run()); await until(lambda: b.state == "trading", t)
        w.fail = 4; await real_pause(20); assert b.state == "trading"
        b.stop_flag = True; await asyncio.wait_for(t, 10); assert b.state == "done" and flat(b)
    asyncio.run(go())

@pytest.mark.parametrize("bad", [dict(asset="DOGE"), dict(max_loss=6000), dict(leverage=50), dict(capital=1)])
def test_limits_are_enforced(bad):
    with pytest.raises(ValueError): Config(**(dict(asset="BTC", capital=10_000, max_loss=400) | bad)).check()

def test_short_session_buys_protection_to_match_its_grid(make):
    async def go():
        w = World(); b = make(w, hours=.5); t = asyncio.create_task(b.run()); await until(lambda: b.state == "trading", t)
        need = b.grid.lot * b.grid.levels
        for cp in "PC":
            net = sum(l.qty for l in b.legs if l.cp == cp); assert need * .99 <= net <= need * 1.6, (cp, net, need)
        assert worst_case(b.grid, b.legs)[0] >= -400
        b.stop_flag = True; await asyncio.wait_for(t, 10); assert flat(b)
    asyncio.run(go())
