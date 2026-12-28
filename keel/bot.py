"""The live bot: read -> decide -> protect -> trade -> manage -> report.

Order of operations is the safety argument. Option legs are filled first; the grid is
then sized to whatever protection really filled. From that moment the worst case is
held by contracts on the exchange, so it stays capped even if this process dies."""
from __future__ import annotations
import asyncio, secrets, time
from dataclasses import asdict, dataclass, replace
from math import ceil, floor, sqrt
from .core import Costs, Grid, Leg, breakout_plan, fit_lot, worst_case
from .exchange import ApiError, Public, DEMO
from .forecast import Forecaster
from .market import expiry_ts, f, read
from .planner import Quote, Settings, make_plan

TICK = 2.0          # seconds between management passes
REREAD = 300        # seconds between full market reads
BREAK = 0.5         # breakout: this many steps beyond the last level


@dataclass(frozen=True)
class Config:
    asset: str
    capital: float
    max_loss: float
    leverage: float = 3.0
    hours: float = 24.0

    def check(self):
        if self.asset not in ("BTC", "ETH", "XAUT"): raise ValueError("Pick BTC, ETH or XAUT")
        if not 50 <= self.capital <= 1e6: raise ValueError("Amount must be between $50 and $1,000,000")
        if not .01 * self.capital <= self.max_loss <= .5 * self.capital: raise ValueError("Maximum loss must be 1% to 50% of the amount")
        if not 1 <= self.leverage <= 10: raise ValueError("Leverage must be 1x to 10x")
        if not .1 <= self.hours <= 24 * 30: raise ValueError("Duration must be between 6 minutes and 30 days")
        return self


class Bot:
    def __init__(self, cfg: Config, broker, live: Public, demo: Public):
        self.cfg, self.br, self.live, self.demo = cfg.check(), broker, live, demo
        self.sym = cfg.asset + "USD"; self.sid = "K" + secrets.token_hex(3)
        self.state, self.feed, self.grid, self.legs = "starting", [], None, []
        self.orders, self.level, self.n, self.gen = {}, 0, 0, 0
        self.cash = self.fut = self.fees = self.opt_cash = 0.0
        self.optpos, self.marks, self.seen, self.filled, self.gone = {}, {}, set(), {}, {}
        self.grid_fills = self.opt_fills = self.orders_sent = self.breakouts = 0
        self.started = time.time(); self.ends = self.started + cfg.hours * 3600
        self.active_s = 0.0; self.read = None; self.sigma = None; self.stop_flag = False
        self.curve, self.summary, self.worst, self.structure = [], None, None, None
        self.costs = Costs()

    # ---------- helpers
    def say(self, kind, text): self.feed.append({"t": time.time(), "kind": kind, "text": text})
    def px(self, p): return round(round(p / self.tick) * self.tick, 8)
    def usd(self, x): return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"
    def cid(self, tag): self.n += 1; return f"{self.sid}-{tag}-{self.n}"[:32]

    async def spec(self, sym):
        p = await self.demo.product(sym); return float(p["contract_value"]), float(p["tick_size"]), p["id"]

    @property
    def spot(self): return self.marks.get(self.sym, 0.0)
    def equity(self):
        return self.cash + self.fut * self.cv * self.spot + sum(q * self.ocv * self.marks.get(s, 0) for s, q in self.optpos.items())

    async def sync(self):
        """Book new fills into the ledger. The exchange, not our memory, is the truth."""
        for x in await self.br.fills((self.started - 5) * 1e6):
            cid = self.orders_by_id.get(str(x["order_id"]))       # fills carry the order id only, as a string
            if x["id"] in self.seen or cid is None: continue
            oid = str(x["order_id"]); self.filled[oid] = self.filled.get(oid, 0) + int(float(x["size"]))
            self.seen.add(x["id"]); s = x["product_symbol"]; q = int(float(x["size"])) * (1 if x["side"] == "buy" else -1)
            fee = abs(f(x.get("commission"))); v = q * f(x["price"]); self.fees += fee
            if s == self.sym: self.fut += q; self.cash -= v * self.cv + fee; self.grid_fills += "-g" in cid
            else: self.optpos[s] = self.optpos.get(s, 0) + q; self.cash -= v * self.ocv + fee; self.opt_cash -= v * self.ocv + fee; self.opt_fills += 1

    async def send(self, sym, side, size, tag, **kw):
        cid = self.cid(tag); o = await self.br.place(sym, side, size, cid, **kw)
        self.orders_by_id[str(o["id"])] = cid; self.orders_sent += 1
        return o | {"client_order_id": cid, "size": int(size)}

    async def refresh_marks(self):
        ts = await asyncio.gather(*[self.demo.ticker(s) for s in [self.sym] + [s for s, q in self.optpos.items() if q]])
        for t in ts: self.marks[t["symbol"]] = f(t["mark_price"])

    # ---------- decide
    async def look(self):
        chain = await self.live.chain(self.cfg.asset)
        self.read = await read(self.live, self.cfg.asset, self.expiry, chain)

    async def pick_quotes(self):
        """Executable demo quotes for the nearest expiry that has a tradable chain."""
        ch = await self.demo.chain(self.cfg.asset); by = {}
        for x in ch:
            q = x.get("quotes") or {}; b, a = f(q.get("best_bid")), f(q.get("best_ask")); e = expiry_ts(x["symbol"])
            if e - time.time() > 6 * 3600 and b > 0 and a > b and (a - b) / (a + b) < .15:
                by.setdefault(e, []).append(Quote(x["symbol"][0], f(x["strike_price"]), e, b, a, x["symbol"]))
        for e in sorted(by):
            if sum(q.cp == "P" for q in by[e]) >= 4 and sum(q.cp == "C" for q in by[e]) >= 4: return e, by[e]
        raise RuntimeError("No demo option expiry has enough two-sided quotes right now")

    async def open_plan(self):
        self.expiry, quotes = await self.pick_quotes()
        await self.refresh_marks(); await self.look()
        day, trail, ai = await self.fc.daily_vol(self.live); T = (self.expiry - time.time()) / 86400
        self.sigma, self.trail = day, trail
        budget = self.cfg.max_loss + self.equity() - self.reserve
        # Short sessions use a narrow grid far inside the option strikes, so it can only be small; buy protection to match.
        size = .4 if self.cfg.hours < 6 else 1.0
        plan = make_plan(self.spot, day * sqrt(T), quotes, budget * .97 * size, self.cfg.capital * self.cfg.leverage * size, self.costs)
        if plan is None: raise RuntimeError("No plan fits the current option chain")
        r = self.read; iv = (r.iv or 0) / sqrt(365)
        view = "cheap" if iv and iv < day * .95 else "expensive" if iv > day * 1.05 else "fairly priced"
        self.say("read", f"{self.cfg.asset} is {self.usd(r.spot)}. AI expects moves of about {day:.1%} a day (last 24h: {trail:.1%}). Options price in {iv:.1%}, so protection looks {view}."
                 + (f" Biggest option positions sit at {r.put_wall:,.0f} below and {r.call_wall:,.0f} above." if r.put_wall and r.call_wall else ""))
        n = floor(plan.grid.lot / self.cv)
        if n < 1: raise RuntimeError("Maximum loss is too small for one contract per level. Raise the amount or maximum loss.")
        self.structure = plan.structure; scale = n * self.cv / plan.grid.lot; self.legs = []
        longs = [l for l in plan.legs if l.qty > 0]; shorts = [l for l in plan.legs if l.qty < 0]
        for l in longs + shorts:           # cover is always bought before anything is sold
            want = (ceil if l.qty > 0 else floor)(abs(l.qty) * scale / self.ocv - 1e-9 * (1 if l.qty > 0 else -1))
            if want < 1: continue
            got, avg = await self.fill_option(l, want)
            if got:
                self.legs.append(replace(l, qty=got * self.ocv * (1 if l.qty > 0 else -1), price=avg))
                self.say("option", f"{'Bought' if l.qty > 0 else 'Sold'} {got} {self.cfg.asset} {'puts' if l.cp == 'P' else 'calls'} at strike {l.strike:,.0f} for {self.usd(avg)}: "
                         + ("limits the loss if price breaks out this way." if l.qty > 0 else "collects premium to help pay for the protection."))
        step = plan.grid.step
        if self.cfg.hours < 6:       # a day-sized grid would barely trade in a short session
            step = min(step, max(4 * self.costs.maker * self.spot, self.spot * day * sqrt(self.cfg.hours / 24) / plan.grid.levels))
            self.say("adapt", f"Short session, so levels are {step / self.spot:.2%} apart instead of {plan.grid.step / self.spot:.2%}. That means more trades and more fees.")
        await self.launch_grid(self.spot, step, plan.grid.levels, n)

    async def fill_option(self, l, want):
        """Marketable limit, then walk up to 6% through; returns filled size and average price."""
        side = "buy" if l.qty > 0 else "sell"; _, tk, _ = await self.spec(l.symbol); got = 0; paid = 0.0
        for k in range(4):
            q = (await self.demo.ticker(l.symbol)).get("quotes") or {}
            ref = f(q.get("best_ask" if side == "buy" else "best_bid")) or l.price
            p = ref * (1 + .02 * k * (1 if side == "buy" else -1)); p = round((ceil if side == "buy" else floor)(p / tk - 1e-9) * tk, 8)
            o = await self.send(l.symbol, side, want - got, "o", price=max(tk, p)); await asyncio.sleep(1.5)
            await self.br.cancel(o); await asyncio.sleep(.5)
            before = self.optpos.get(l.symbol, 0); c0 = self.opt_cash; fee0 = self.fees; await self.sync()
            d = abs(self.optpos.get(l.symbol, 0) - before)
            if d: got += d; paid += abs(self.opt_cash - c0) - (self.fees - fee0) * (1 if side == "buy" else -1)
            if got >= want: break
        if got < want: self.say("warn", f"Only {got} of {want} filled at strike {l.strike:,.0f}. The grid is sized to the protection that did fill.")
        return got, paid / (got * self.ocv) if got else 0.0

    def realised(self):
        """P&L with futures marked now, excluding premium still tied up in open option legs."""
        return self.cash + self.fut * self.cv * self.spot + sum(l.qty * l.price for l in self.legs)

    async def launch_grid(self, center, step, levels, max_lots):
        await self.clear_grid(); await self.refresh_marks()
        center = self.px(center); step = self.px(step)
        room = self.cfg.max_loss * .97 + self.realised() - self.reserve
        lot = fit_lot(center, step, levels, self.legs, room, max_lots * self.cv, self.fut * self.cv, center)
        n = floor(lot / self.cv + 1e-9)
        if n < 1:
            self.grid = None; self.say("warn", "Loss budget left is too small for another grid. Holding the protected position."); return
        self.grid = Grid(center, step, levels, n * self.cv); self.lots = n; self.level = 0; self.gen += 1
        w, at = worst_case(self.grid, self.legs, self.fut * self.cv, center)
        self.worst = self.realised() + w - self.reserve
        self.say("grid", f"New grid around {center:,.2f}: {levels} buys and {levels} sells, {step / center:.2%} apart, {n} contracts each. Worst case at option expiry, whatever the price: {self.usd(self.worst)}.")
        await self.quote()

    # ---------- manage
    async def quote(self):
        """Keep exactly the orders the grid wants resting."""
        g = self.grid
        if not g: return
        want = {("buy", i) for i in range(-g.levels, self.level)} | {("sell", i) for i in range(self.level + 1, g.levels + 1)}
        for k in [k for k in self.orders if k not in want]: await self.br.cancel(self.orders.pop(k))
        for side, i in sorted(want - set(self.orders), key=lambda k: abs(k[1] - self.level)):
            p = self.px(g.center + i * g.step)
            try: self.orders[(side, i)] = await self.send(self.sym, side, self.lots, f"g{self.gen}{side[0]}{i}", price=p, post_only=True)
            except ApiError as e:
                if "post_only" not in str(e.code): raise     # price already there: retry next pass

    async def track(self):
        """Advance the level for every grid order that has completed."""
        live = {str(o["id"]) for o in await self.br.open_orders()}; await self.sync()
        for k in sorted([k for k, o in self.orders.items() if str(o["id"]) not in live], key=lambda k: abs(k[1] - self.level)):
            o = self.orders[k]; got = self.filled.get(str(o["id"]), 0)
            if got < o["size"]:            # gone but not (fully) filled: give fills a moment to arrive, then re-place the rest
                self.gone[k] = self.gone.get(k, 0) + 1
                if self.gone[k] < 5: continue
                self.gone.pop(k); self.orders.pop(k); self.say("warn", f"Delta cancelled a {k[0]} order. Placing it again.")
                p = self.px(self.grid.center + k[1] * self.grid.step)
                try: self.orders[k] = await self.send(self.sym, k[0], o["size"] - got, f"g{self.gen}{k[0][0]}{k[1]}", price=p)
                except ApiError as e: self.say("warn", f"Could not re-place it ({e.code}). Trying again shortly.")
                continue
            self.gone.pop(k, None); self.orders.pop(k); self.level += -1 if k[0] == "buy" else 1
            self.say("fill", f"{'Bought' if k[0] == 'buy' else 'Sold'} {self.lots} at {self.px(self.grid.center + k[1] * self.grid.step):,.2f}.")

    async def clear_grid(self):
        for o in await self.br.open_orders():
            if str(o.get("client_order_id")).startswith(self.sid): await self.br.cancel(o)
        self.orders.clear(); self.gone.clear(); await self.sync()

    async def flatten_futures(self, keep=0):
        for _ in range(5):
            await self.sync(); d = self.fut - keep
            if not d: return
            await self.send(self.sym, "sell" if d > 0 else "buy", abs(d), "x", reduce_only=True); await asyncio.sleep(1)
        await self.sync()
        if self.fut != keep: raise RuntimeError(f"{self.fut - keep} futures contracts could not be closed")

    async def breakout(self):
        up = self.spot > self.grid.center; self.breakouts += 1; g = self.grid
        await self.clear_grid(); await self.refresh_marks()
        left = self.cfg.max_loss * .97 + self.realised() - self.reserve
        kept, _ = breakout_plan(self.spot, g.step, g.levels, self.legs, self.fut * self.cv, left, self.lots * self.cv)
        keep = int(kept / self.cv); was = self.fut; await self.flatten_futures(keep); side = "calls" if up else "puts"
        share = 1 - keep / was if was else 1
        self.say("breakout", f"Price broke {'above' if up else 'below'} the grid. " + (f"Closed {share:.0%} of the losing futures and kept the {side}, so the position gains if the move continues."
                 if share else f"The {side} already cover the futures, and closing now could break your limit on a snap-back, so both stay on."))
        await self.launch_grid(self.spot, g.step, g.levels, self.lots)

    async def close_all(self, why):
        self.state = "closing"; self.say("stop", why); await self.clear_grid(); await self.flatten_futures()
        # buy back shorts before selling the longs that cover them
        for s, q in sorted(self.optpos.items(), key=lambda x: x[1]):
            _, tk, _ = await self.spec(s)
            for k in range(6):
                q = self.optpos.get(s, 0)
                if not q: break
                qt = (await self.demo.ticker(s)).get("quotes") or {}; bid, ask = f(qt.get("best_bid")), f(qt.get("best_ask"))
                p = (bid * (1 - .03 * k) if q > 0 else ask * (1 + .03 * k))
                if p <= 0: break
                p = round((floor if q > 0 else ceil)(p / tk) * tk, 8)
                o = await self.send(s, "sell" if q > 0 else "buy", abs(q), "c", price=max(tk, p), reduce_only=True)
                await asyncio.sleep(1.5); await self.br.cancel(o); await self.sync()
            if self.optpos.get(s): self.say("warn", f"{s}: {self.optpos[s]} contracts had no buyer. They stay open until expiry.")
        self.legs = []; self.grid = None

    async def settle_expired(self):
        # Options settle on a 30-minute average, so futures are unwound evenly across the same window.
        await self.clear_grid(); start = self.fut; self.grid = None
        self.say("option", "Options expire within 30 minutes. Closing futures in even slices to match the settlement average.")
        for i in range(1, 11):
            await asyncio.sleep(max(0, self.expiry - 1800 + 180 * i - 90 - time.time()))
            if self.stop_flag: return
            await self.flatten_futures(int(start * (1 - i / 10)))
        await asyncio.sleep(max(0, self.expiry - time.time()) + 90)
        st = [c["close"] for c in await self.live.candles("MARK:" + self.sym, "1m", self.expiry - 1800, self.expiry)]
        avg = sum(map(float, st)) / len(st); v = sum(replace(l, price=0).payoff(avg) for l in self.legs)
        self.cash += v; self.opt_cash += v; self.optpos.clear(); self.legs = []; self.grid = None
        self.say("option", f"Options expired and paid {self.usd(v)}. Renewing protection for the next expiry.")

    async def run(self):
        self.orders_by_id = {}; self.fc = Forecaster(self.cfg.asset)
        # held back for the cost of closing everything at market
        self.reserve = .001 * self.cfg.capital
        try:
            self.cv, self.tick, pid = await self.spec(self.sym); self.ocv = self.cv; self.expiry = None
            await self.br.set_leverage(pid, int(self.cfg.leverage)); await self.refresh_marks()
            self.say("start", f"Session {self.sid} on {self.br.name}. Amount {self.usd(self.cfg.capital)}, maximum loss {self.usd(self.cfg.max_loss)}. Both are now locked.")
            await self.open_plan(); self.state = "trading"; last = time.time(); reread = time.time(); fails = 0
            while not self.stop_flag and time.time() < self.ends:
                await asyncio.sleep(TICK)
                try:
                    await self.refresh_marks(); await self.track(); now = time.time()
                    if self.grid: self.active_s += now - last
                    last = now; eq = self.equity()
                    if not self.curve or now - self.curve[-1][0] > 15: self.curve.append((now, round(eq, 4)))
                    if eq <= -self.cfg.max_loss * .95: await self.close_all("Maximum loss is close. Closing everything now."); break
                    if self.expiry - now < 1800:
                        await self.settle_expired()
                        if not self.stop_flag: await self.open_plan()
                        continue
                    g = self.grid
                    if g and abs(self.level) == g.levels and abs(self.spot - g.center) > (g.levels + BREAK) * g.step: await self.breakout()
                    else: await self.quote()
                    if now - reread > REREAD: reread = now; await self.review()
                    fails = 0
                except ApiError as e:
                    fails += 1; self.say("warn", f"Exchange call failed ({e.code}). Retrying; protection stays in place.")
                    if fails >= 10: raise
                    await asyncio.sleep(min(30, 2 ** fails))
            if self.state == "trading": await self.close_all("Stop pressed. Closing all positions." if self.stop_flag else "Session time is up. Closing all positions.")
            self.state = "done"
        except Exception as e:
            self.say("error", f"{type(e).__name__}: {e}")
            try: await self.close_all("Stopping because of an error. Closing all positions."); self.state = "done"
            except Exception as e2: self.state = "error"; self.say("error", f"Could not close everything: {e2}. Check open positions on Delta demo.")
        self.finish()

    async def review(self):
        """Re-read the market; reshape the grid when the forecast has moved and we are near flat."""
        old = self.sigma; day, self.trail, _ = await self.fc.daily_vol(self.live); await self.look(); g = self.grid
        if g and abs(self.level) <= 1 and abs(day / old - 1) > .15:
            step = g.step * day / old; self.sigma = day; await self.clear_grid(); await self.flatten_futures()
            self.say("adapt", f"AI volatility forecast moved from {old:.1%} to {day:.1%} a day, so grid spacing goes from {g.step / g.center:.2%} to {step / g.center:.2%}.")
            await self.launch_grid(self.spot, step, g.levels, self.lots)

    def finish(self):
        net = self.equity(); T = max(1, time.time() - self.started)
        self.summary = {"net": net, "fees": self.fees, "options": self.opt_cash + sum(q * self.ocv * self.marks.get(s, 0) for s, q in self.optpos.items()) if self.optpos else self.opt_cash,
                        "grid_fills": self.grid_fills, "option_fills": self.opt_fills, "orders": self.orders_sent, "breakouts": self.breakouts,
                        "active": self.active_s / T, "minutes": T / 60, "open_left": {s: q for s, q in self.optpos.items() if q}, "max_loss": self.cfg.max_loss}
        self.say("summary", f"Finished. Net result {self.usd(net)} after {self.usd(self.fees)} in fees, {self.grid_fills} grid fills and {self.opt_fills} option fills.")

    def view(self):
        g = self.grid
        return {"sid": self.sid, "state": self.state, "broker": self.br.name, "config": asdict(self.cfg), "spot": self.spot,
                "equity": self.equity() if self.spot else 0, "fees": self.fees, "worst": self.worst, "level": self.level, "futures": self.fut, "sigma": self.sigma,
                "structure": self.structure, "grid": asdict(g) if g else None, "ends": self.ends, "started": self.started, "expiry": getattr(self, "expiry", None),
                "orders": sorted([{"side": k[0], "price": self.px(g.center + k[1] * g.step), "size": self.lots, "id": o["client_order_id"]} for k, o in self.orders.items()] if g else [], key=lambda o: -o["price"]),
                "legs": [{"cp": l.cp, "strike": l.strike, "qty": self.optpos.get(l.symbol, 0), "paid": l.price, "mark": self.marks.get(l.symbol), "symbol": l.symbol} for l in self.legs],
                "read": asdict(self.read) if self.read else None, "feed": self.feed[-200:], "curve": self.curve[-1500:], "summary": self.summary,
                "grid_fills": self.grid_fills, "option_fills": self.opt_fills}
