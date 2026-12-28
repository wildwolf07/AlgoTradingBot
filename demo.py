"""Single-tenant Delta India testnet adapter. No configurable execution host."""

import hashlib
import hmac
import json
import os
import time
import uuid
from urllib.parse import urlencode

import requests

from market import DEMO, read


def ready():
    return all(os.environ.get(key) for key in ("DELTA_DEMO_KEY", "DELTA_DEMO_SECRET"))


def private(method, route, **fields):
    path = "/v2/" + route
    query = "?" + urlencode(fields) if method == "GET" and fields else ""
    body = json.dumps(fields, separators=(",", ":")) if method != "GET" else ""
    ts = str(int(time.time()))
    payload = (method + ts + path + query + body).encode()
    signature = hmac.new(
        os.environ["DELTA_DEMO_SECRET"].encode(), payload, hashlib.sha256
    ).hexdigest()
    headers = {
        "api-key": os.environ["DELTA_DEMO_KEY"],
        "timestamp": ts,
        "signature": signature,
        "Content-Type": "application/json",
        "User-Agent": "PulseIITM/1",
    }
    r = requests.request(
        method,
        DEMO + path + query,
        headers=headers,
        data=body,
        timeout=6,
        allow_redirects=False,
    )
    data = r.json()
    if not r.ok or not data.get("success"):
        raise RuntimeError(str(data.get("error", {}).get("code", "Delta error")))
    if (data.get("meta") or {}).get("after"):
        raise RuntimeError("Unexpected pagination on isolated demo account")
    return data["result"]


def quote(symbol):
    ticker = read(DEMO, "tickers/" + symbol)
    q = ticker["quotes"]
    bid, ask = float(q["best_bid"]), float(q["best_ask"])
    if not 0 < bid <= ask or abs(ticker["timestamp"] / 1e6 - time.time()) > 15:
        raise ValueError("Stale or crossed demo quote")
    return bid, ask


class Broker:
    def __init__(self, symbol, leverage):
        product = read(DEMO, "products/" + symbol)
        self.pid = product["id"]
        self.tick = float(product["tick_size"])
        self.unit = float(product["contract_value"])
        self.start = int(time.time() * 1e6)
        self.prefix = uuid.uuid4().hex[:12]
        if self.position() or self.orders():
            raise RuntimeError("Use an empty dedicated demo account")
        if product["contract_type"] == "perpetual_futures":
            private(
                "POST", f"products/{self.pid}/orders/leverage", leverage=str(leverage)
            )

    def position(self):
        return int(private("GET", "positions", product_id=self.pid)["size"])

    def orders(self):
        return private("GET", "orders", product_ids=self.pid, states="open,pending")

    def fills(self):
        return private(
            "GET", "fills", product_ids=self.pid, start_time=self.start, page_size=100
        )

    def send(self, side, size, **kwargs):
        return private(
            "POST",
            "orders",
            product_id=self.pid,
            side=side,
            size=size,
            client_order_id=self.prefix + uuid.uuid4().hex[:12],
            **kwargs,
        )

    def enter(self, side, price, stop, target):
        def fmt(p):
            return str(round(round(p / self.tick) * self.tick, 8))

        return self.send(
            side,
            1,
            order_type="limit_order",
            limit_price=fmt(price),
            time_in_force="ioc",
            bracket_stop_trigger_method="mark_price",
            bracket_stop_loss_price=fmt(stop),
            bracket_take_profit_price=fmt(target),
        )

    def protected(self, size):
        return any(
            o.get("stop_order_type") == "stop_loss"
            and o.get("stop_price")
            and o["side"] == ("sell" if size > 0 else "buy")
            and abs(int(o["size"])) >= abs(size)
            for o in self.orders()
        )

    def flatten(self):
        size = self.position()
        if size:
            self.send(
                "sell" if size > 0 else "buy",
                abs(size),
                order_type="market_order",
                reduce_only=True,
                time_in_force="ioc",
            )
        for _ in range(5):
            time.sleep(0.5)
            if not self.position() and not self.orders():
                return
        raise RuntimeError("Check residual position or orders on Delta demo")


def option(asset, direction, edge, spot, budget, capital):
    """Long premium only. First-order scenario, never rely on a stop for premium risk."""
    if edge < 45:
        return
    chain = read(
        DEMO,
        "tickers",
        contract_types="call_options" if direction == 1 else "put_options",
        underlying_asset_symbols=asset[:-3],
    )
    best = None
    for t in chain:
        try:
            q = t["quotes"]
            ask, bid = float(q["best_ask"]), float(q["best_bid"])
            delta = float(t["greeks"]["delta"]) * direction
            unit = float(t["contract_value"])
            if not (
                0.4 < delta < 0.75
                and 0 < bid < ask
                and t["product_trading_status"] == "operational"
            ):
                continue
            if abs(t["timestamp"] / 1e6 - time.time()) > 15 or unit * spot > capital:
                continue
            fee = 0.000118 * spot
            if unit * (ask + 2 * fee) > budget:
                continue
            gain = delta * spot * edge / 10000 - (ask - bid) - 2 * fee
            if gain > 0 and (not best or gain > best[0]):
                best = (gain, t["symbol"], delta)
        except (KeyError, ValueError, TypeError):
            continue
    return best
