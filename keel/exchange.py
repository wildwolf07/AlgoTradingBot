"""Delta Exchange clients. Signals come from the live public API; orders go ONLY to demo.

The trading host is a constant, not a setting, so this code cannot be pointed at a
real-money account by a config mistake."""
from __future__ import annotations
import asyncio, hashlib, hmac, itertools, json, time
from urllib.parse import urlencode
import httpx

LIVE = "https://api.india.delta.exchange"      # public market data only
DEMO = "https://cdn-ind.testnet.deltaex.org"   # all orders


class ApiError(RuntimeError):
    def __init__(self, status, body):
        self.status, self.body = status, body
        err = body.get("error") if isinstance(body, dict) else body
        self.code = err.get("code") if isinstance(err, dict) else str(err)
        super().__init__(f"{status} {self.code}: {json.dumps(err)[:300]}")


class Public:
    def __init__(self, base=LIVE):
        self.http = httpx.AsyncClient(base_url=base, timeout=10, headers={"User-Agent": "python-3.13"})

    async def get(self, path, **params):
        for attempt in range(4):
            try:
                r = await self.http.get(path, params=params)
                if r.status_code == 200:
                    return r.json()["result"]
                if r.status_code not in (429, 500, 502, 503, 504):
                    raise ApiError(r.status_code, r.json())
            except (httpx.HTTPError, json.JSONDecodeError):
                pass
            await asyncio.sleep(.5 * 2 ** attempt)
        raise ApiError(0, {"error": {"code": f"unreachable {path}"}})

    async def ticker(self, sym): return await self.get(f"/v2/tickers/{sym}")
    async def book(self, sym, depth=20): return await self.get(f"/v2/l2orderbook/{sym}", depth=depth)
    async def trades(self, sym):
        r = await self.get(f"/v2/trades/{sym}")
        return r.get("trades", r) if isinstance(r, dict) else r
    async def candles(self, sym, res, start, end):
        r = await self.get("/v2/history/candles", symbol=sym, resolution=res, start=int(start), end=int(end))
        return sorted(r or [], key=lambda x: x["time"])
    async def chain(self, asset):
        return [x for x in await self.get("/v2/tickers", contract_types="call_options,put_options",
                                          underlying_asset_symbols=asset) if x["underlying_asset_symbol"] == asset]
    async def product(self, sym): return await self.get(f"/v2/products/{sym}")


class DemoBroker:
    """Signed client for the Delta demo account."""
    name = "Delta demo account"

    def __init__(self, key, secret):
        self.key, self.secret = key, secret
        self.http = httpx.AsyncClient(base_url=DEMO, timeout=10)

    def _headers(self, method, path, query, body):
        ts = str(int(time.time()))
        msg = method + ts + path + (("?" + query) if query else "") + body
        return {"api-key": self.key, "timestamp": ts, "User-Agent": "python-3.13", "Content-Type": "application/json",
                "signature": hmac.new(self.secret.encode(), msg.encode(), hashlib.sha256).hexdigest()}

    async def call(self, method, path, params=None, body=None):
        q = urlencode(params or {}); b = json.dumps(body, separators=(",", ":")) if body is not None else ""
        # Only reads are retried: a timed-out order may have reached the exchange.
        for attempt in range(4 if method == "GET" else 1):
            try:
                r = await self.http.request(method, path + (("?" + q) if q else ""), content=b or None,
                                            headers=self._headers(method, path, q, b))
            except httpx.HTTPError as e:
                err = ApiError(0, {"error": {"code": type(e).__name__}})
            else:
                data = r.json() if r.content else {}
                if r.status_code == 200 and data.get("success", True):
                    return data
                err = ApiError(r.status_code, data)
                if r.status_code not in (429, 500, 502, 503, 504):
                    raise err
            await asyncio.sleep(.5 * 2 ** attempt)
        raise err

    async def place(self, symbol, side, size, cid, price=None, post_only=False, reduce_only=False, stop=None):
        body = {"product_symbol": symbol, "side": side, "size": int(size), "client_order_id": cid,
                "order_type": "limit_order" if price is not None else "market_order"}
        if price is not None: body |= {"limit_price": str(price), "time_in_force": "gtc", "post_only": post_only}
        if reduce_only: body["reduce_only"] = True
        if stop is not None: body |= {"stop_order_type": "stop_loss_order", "stop_price": str(stop), "stop_trigger_method": "mark_price"}
        try:
            return (await self.call("POST", "/v2/orders", body=body))["result"]
        except ApiError as e:
            if e.status == 0 or e.status >= 500:   # outcome unknown: ask before assuming
                await asyncio.sleep(1)
                found = await self.find(cid)
                if found: return found
            raise

    async def find(self, cid):
        try:
            return (await self.call("GET", f"/v2/orders/client_order_id/{cid}"))["result"]
        except ApiError as e:
            if e.status in (400, 404): return None
            raise

    async def cancel(self, order):
        try:
            await self.call("DELETE", "/v2/orders", body={"id": order["id"], "product_id": order["product_id"]})
        except ApiError as e:
            if e.status not in (400, 404): raise    # already filled or gone

    async def _pages(self, path, limit=2000, **params):
        out, after = [], None
        while len(out) < limit:
            p = params | {"page_size": 100} | ({"after": after} if after else {})
            d = await self.call("GET", path, p); out += d["result"]
            after = (d.get("meta") or {}).get("after")
            if not after or not d["result"]: break
        return out

    async def open_orders(self): return await self._pages("/v2/orders", states="open,pending")
    async def fills(self, since_us): return await self._pages("/v2/fills", start_time=int(since_us))
    async def positions(self): return (await self.call("GET", "/v2/positions/margined"))["result"]
    async def balance(self):
        r = (await self.call("GET", "/v2/wallet/balances"))["result"]
        return next((float(x["available_balance"]) for x in r if x.get("asset_symbol") in ("USD", "USDT")), 0.0)
    async def set_leverage(self, pid, lev): return await self.call("POST", f"/v2/products/{pid}/orders/leverage", body={"leverage": str(lev)})


class PaperBroker:
    """Same interface, filled against the demo exchange's real quotes. No key needed."""
    name = "Paper (live demo prices)"

    def __init__(self, public: Public, balance=10_000.0):
        self.pub, self.bal, self.orders, self.done = public, balance, {}, []
        self.pos, self.ids, self.spec = {}, itertools.count(1), {}

    async def _q(self, sym):
        t = await self.pub.ticker(sym); q = t.get("quotes") or {}
        m = float(t["mark_price"])
        return float(q.get("best_bid") or 0) or m * .98, float(q.get("best_ask") or 0) or m * 1.02, m

    async def _fill(self, o, price, role):
        if o["product_symbol"] not in self.spec:
            self.spec[o["product_symbol"]] = await self.pub.product(o["product_symbol"])
        s = self.spec[o["product_symbol"]]; cv = float(s["contract_value"]); n = o["size"] * cv
        rate = float(s["maker_commission_rate" if role == "maker" else "taker_commission_rate"])
        opt = o["product_symbol"][:2] in ("C-", "P-")
        spot = float((await self.pub.ticker(o["product_symbol"]))["spot_price"]) if opt else price
        fee = min(rate * spot * n, .1 * price * n) if opt else rate * price * n
        sg = 1 if o["side"] == "buy" else -1
        self.pos[o["product_symbol"]] = self.pos.get(o["product_symbol"], 0) + sg * o["size"]
        self.bal -= sg * price * n * opt + fee
        o |= {"state": "closed", "unfilled_size": 0, "average_fill_price": str(price)}
        self.orders.pop(o["id"], None)
        self.done.append({"id": next(self.ids), "order_id": o["id"], "client_order_id": o["client_order_id"], "side": o["side"], "size": o["size"],
                          "price": str(price), "commission": str(fee * 1.18), "role": role, "product_symbol": o["product_symbol"],
                          "created_at": time.time()})

    async def place(self, symbol, side, size, cid, price=None, post_only=False, reduce_only=False, stop=None):
        b, a, _ = await self._q(symbol)
        o = {"id": next(self.ids), "product_id": symbol, "product_symbol": symbol, "side": side, "size": int(size), "unfilled_size": int(size),
             "client_order_id": cid, "limit_price": price, "stop_price": stop, "reduce_only": reduce_only, "state": "open"}
        cross = price is None or (price >= a if side == "buy" else price <= b)
        if stop is None and cross:
            if post_only: raise ApiError(400, {"error": {"code": "immediate_execution_post_only"}})
            await self._fill(o, a if side == "buy" else b, "taker")
        else: self.orders[o["id"]] = o
        return o

    async def match(self):
        for sym in {o["product_symbol"] for o in self.orders.values()}:
            b, a, m = await self._q(sym)
            for o in list(self.orders.values()):
                if o["product_symbol"] != sym: continue
                buy = o["side"] == "buy"
                if o["stop_price"] is not None:
                    if (m >= o["stop_price"]) if buy else (m <= o["stop_price"]):
                        p = self.pos.get(sym, 0); room = max(0, -p) if buy else max(0, p)
                        if o["reduce_only"]: o["size"] = min(o["size"], int(room))
                        if o["size"]: await self._fill(o, a if buy else b, "taker")
                        else: self.orders.pop(o["id"])
                elif (a <= o["limit_price"]) if buy else (b >= o["limit_price"]):
                    await self._fill(o, o["limit_price"], "maker")

    async def find(self, cid): return next((o for o in self.orders.values() if o["client_order_id"] == cid), None)
    async def cancel(self, o): self.orders.pop(o["id"], None)
    async def open_orders(self): await self.match(); return list(self.orders.values())
    async def fills(self, since_us): return [f for f in self.done if f["created_at"] * 1e6 >= since_us]
    async def positions(self): return [{"product_symbol": s, "size": n} for s, n in self.pos.items() if n]
    async def balance(self): return self.bal
    async def set_leverage(self, pid, lev): return None
