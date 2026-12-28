import threading
import time
from datetime import UTC, datetime
from functools import lru_cache

from demo import Broker, option, quote, ready
from market import candles
from model import COST, H, features, predict
from train import train


@lru_cache(maxsize=2)
def bundle(asset):
    return train(asset)


def plan(p):
    choices = {
        "asset": ["BTCUSD", "ETHUSD"],
        "direction": ["Both", "Long", "Short"],
        "style": ["Adaptive", "Breakout", "Pullback", "Bounce"],
        "mode": ["Replay", "Demo"],
        "streak": ["Break", "End"],
    }
    limits = {
        "capital": (10, 10000),
        "loss": (0.1, 500),
        "minutes": (25, 120),
        "goal": (0.1, 1000),
        "leverage": (1, 5),
        "trades": (1, 10),
        "wrong": (0, 1000000),
        "block": (720, 1079),
    }
    out = {}
    for k, values in choices.items():
        if p[k] not in values:
            raise ValueError(k)
        out[k] = p[k]
    for k, (lo, hi) in limits.items():
        v = float(p[k])
        if not lo <= v <= hi:
            raise ValueError(k)
        out[k] = int(v) if k in ("minutes", "leverage", "trades", "block") else v
    if out["loss"] > out["capital"]:
        raise ValueError("loss exceeds capital")
    if out["mode"] == "Demo" and not ready():
        raise ValueError("Demo keys missing")
    return out


def decide(p, x, edges, risk, memory):
    allowed = []
    for j, d in enumerate((1, -1)):
        if p["direction"] not in ("Both", "Long" if d == 1 else "Short"):
            continue
        style = (
            "Breakout"
            if d * x[6] > 0 and d * x[3] > 0
            else "Pullback"
            if d * x[9] > 0
            else "Bounce"
        )
        if p["style"] not in ("Adaptive", style):
            continue
        score = float(edges[j]) + memory.get(style, 0) * risk / 10
        allowed.append((score, d, style))
    return max(allowed, default=(0, 0, "No matching style"))


class Session:
    def __init__(self, p):
        self.p = plan(p)
        self.stop = threading.Event()
        self.state = {
            "status": "Preparing",
            "events": [],
            "prices": [],
            "net": 0,
            "fees": 0,
            "standard": 0,
            "saved": 0,
            "position": "Flat",
            "trades": 0,
            "missed": 0,
            "elapsed": 0,
            "open": 0,
            "orders": "None",
            "asset": p["asset"],
            "mode": p["mode"],
            "minutes": self.p["minutes"],
        }
        self.memory = {}
        self.losses = 0
        self.broker = None
        self.until = 0

    def log(self, msg):
        self.state["events"].insert(0, {"at": self.state["elapsed"], "text": msg})

    def budget(self):
        p, s = self.p, self.state
        return min(p["loss"] / 3, p["loss"] + s["net"])

    def done(self):
        p, s = self.p, self.state
        return (
            self.stop.is_set()
            or s["net"] <= -p["loss"]
            or s["net"] >= p["goal"]
            or s["trades"] >= p["trades"]
            or s["elapsed"] >= p["minutes"]
        )

    def record(self, gross, fees, saving, style, reason, full_cost=None):
        s = self.state
        s["clock"] = None
        s["standard"] += gross - (fees if full_cost is None else full_cost)
        pnl = gross - fees
        s.update(
            net=s["net"] + pnl,
            fees=s["fees"] + fees,
            saved=s["saved"] + saving,
            trades=s["trades"] + 1,
            position="Flat",
            open=0,
            orders="None",
        )
        self.log(f"{reason} · net ${pnl:+.4f} · costs ${fees:.4f}")
        self.memory[style] = 0.5 * self.memory.get(style, 0) + (
            0.5 if pnl > 0 else -0.5
        )
        self.losses = self.losses + 1 if pnl < 0 else 0
        if self.losses >= 3:
            if self.p["streak"] == "End":
                self.stop.set()
            self.until = s["elapsed"] + 5
            self.log("Three losses · " + self.p["streak"])
            self.losses = 0

    def mark(self, price, minute):
        s = self.state
        s.update(elapsed=minute, price=price)
        s["prices"].append(price)
        wrong = self.p["wrong"]
        if wrong and (
            (self.p["direction"] == "Long" and price <= wrong)
            or (self.p["direction"] == "Short" and price >= wrong)
        ):
            self.log("Thesis invalidated")
            self.stop.set()

    def signal(self, x, edges, r):
        edge, d, style = decide(self.p, x, edges, r, self.memory)
        self.state["signal"] = (
            f"{style} · {edge:+.1f} bp forecast · {COST:.1f} bp hurdle"
        )
        return edge, d, style

    def replay(self):
        p, s = self.p, self.state
        rows, _, pred, risk, x = bundle(p["asset"])
        start = p["block"] * 120
        unit = 0.001 if p["asset"] == "BTCUSD" else 0.01
        pos = None
        pending = None
        s["status"] = "Running"
        self.log(
            datetime.fromtimestamp(rows[start]["time"], UTC).strftime(
                "%d %b %Y · %H:%M UTC"
            )
        )
        for m in range(p["minutes"]):
            i = start + m
            bar = rows[i]
            s["elapsed"] = m
            if not pos and self.done():
                break
            if pending and pending[0] == i and not self.stop.is_set():
                _, d, r, style = pending
                pending = None
                price = bar["open"]
                notional = price * unit
                if (
                    notional <= p["capital"] * p["leverage"]
                    and notional * (r + COST) / 10000 <= self.budget()
                ):
                    pos = (price, d, r, style, i)
                    s.update(
                        position=("Long" if d == 1 else "Short") + f" 1 @ {price}",
                        orders=f"Stop {r:.1f} bp · Target {1.6 * r:.1f} bp",
                    )
                    self.log(f"{style} · {s['position']}")
                else:
                    self.log("One lot exceeds remaining risk or exposure")
            self.mark(bar["close"], m)
            if pos:
                price, d, r, style, first = pos

                def move(a, d=d, bar=bar, price=price):
                    return d * (bar[a] / price - 1) * 10000

                ret = move("close")
                s["open"] = notional * (ret - COST) / 10000
                s["clock"] = (30 - (i - first + 1)) * 60
                reason = None
                if move("low" if d == 1 else "high") <= -r:
                    ret = min(-r, move("open"))
                    reason = "Stop"
                elif move("high" if d == 1 else "low") >= 1.6 * r:
                    ret = 1.6 * r
                    reason = "Target"
                elif self.done() or m == p["minutes"] - 1:
                    reason = "Session exit"
                elif i - first + 1 >= H:
                    reason = "Time exit"
                elif s["net"] + s["open"] >= p["goal"]:
                    reason = "Profit goal"
                if reason:
                    self.record(
                        notional * ret / 10000,
                        notional * COST / 10000,
                        notional * 5.9 / 10000,
                        style,
                        reason,
                    )
                    pos = None
            elif not pending and m >= self.until and m + H + 1 < p["minutes"]:
                edge, d, style = self.signal(x[i], pred[i], risk[i])
                if edge > COST:
                    pending = (i + 2, d, risk[i], style)
                    self.log(s["signal"])
            if self.stop.wait(0.20):
                if pos:
                    self.record(
                        notional * ret / 10000,
                        notional * COST / 10000,
                        notional * 5.9 / 10000,
                        style,
                        "Stopped",
                    )
                break

    def live(self):
        p, s = self.p, self.state
        _, models, *_ = bundle(p["asset"])
        start = time.time()
        deadline = start + p["minutes"] * 60
        s["status"] = "Running"
        last = None
        while not self.done():
            now = time.time()
            minute = int(now // 60)
            s["elapsed"] = int((now - start) // 60)
            if now >= deadline - 90:
                break
            if minute == last or now % 60 < 3 or s["elapsed"] < self.until:
                self.stop.wait(1)
                continue
            last = minute
            rows = candles(p["asset"], minute * 60 - 180 * 60, minute * 60)
            x, r = features(rows)
            edges = predict(models, x[-1:], r[-1:])[0]
            spot = float(rows[-1]["close"])
            self.mark(spot, s["elapsed"])
            edge, d, style = self.signal(x[-1], edges, r[-1])
            self.log(s["signal"])
            if edge <= COST or self.done():
                continue
            if now % 28800 > 28800 - 2100:
                self.log("Next funding boundary falls inside maximum holding period")
                continue
            candidate = option(p["asset"], d, edge, spot, self.budget(), p["capital"])
            symbol = candidate[1] if candidate else p["asset"]
            side = 1 if candidate else d
            b = Broker(symbol, p["leverage"])
            bid, ask = quote(symbol)
            price = ask if side == 1 else bid
            delta = candidate[2] if candidate else 1
            distance = max(2 * b.tick, spot * r[-1] * delta / 10000)
            fee = spot * (0.000236 if candidate else 0.00118)
            risk = (price if candidate else distance + b.tick) + fee
            if (
                risk * b.unit > self.budget()
                or price * b.unit > p["capital"] * p["leverage"]
                or (candidate and b.unit * spot > p["capital"])
                or price <= 2 * distance
                or spot * edge * delta / 10000 <= ask - bid + fee + spot * 0.0002
            ):
                self.log("One lot exceeds risk, exposure or current execution cost")
                continue
            if self.done() or time.time() >= deadline - 60:
                break
            self.broker = b
            self.log(f"{style} · {symbol} · one lot with attached stop and target")
            opened = time.time()
            order = b.enter(
                "buy" if side == 1 else "sell",
                price,
                price - side * distance,
                price + side * 1.6 * distance,
            )
            s["orders"] = f"IOC {order['id']} · reconciling"
            time.sleep(0.8)
            size = b.position()
            if not size and not b.fills():
                if b.orders() or int(order["unfilled_size"]) != 1:
                    raise RuntimeError("Ambiguous entry response")
                self.broker = None
                s["missed"] += 1
                s["orders"] = "Unfilled"
                self.log("No fill · refresh price at next decision")
                continue
            s["position"] = f"{symbol} · {size:+} lot"
            reason = "Exchange exit"
            high = 0
            check = 0
            while size:
                now = time.time()
                age = now - opened
                s["elapsed"] = int((now - start) // 60)
                if self.stop.is_set() or now >= deadline or age >= 28 * 60:
                    reason = (
                        "Protect fee window"
                        if age >= 28 * 60 and not candidate
                        else "Session or time exit"
                    )
                    break
                if size != side or not b.protected(size):
                    reason = "Stop unverified · flatten"
                    self.stop.set()
                    break
                s["orders"] = (
                    f"Stop verified · trigger requested {price - side * distance:.3f}"
                )
                bid, ask = quote(symbol)
                px = bid if side == 1 else ask
                move = side * (px - price)
                high = max(high, move)
                s["open"] = (move - fee) * b.unit
                s["clock"] = None if candidate else max(0, int(1800 - age))
                if (
                    s["net"] + s["open"] <= -p["loss"]
                    or s["net"] + s["open"] >= p["goal"]
                ):
                    reason = "Session boundary"
                    self.stop.set()
                    break
                if high >= distance and move < high - 0.55 * distance:
                    reason = "Trailing exit"
                    break
                if now >= check:
                    check = now + 30
                    end = int(now // 60) * 60
                    bars = candles(p["asset"], end - 180 * 60, end)
                    self.mark(float(bars[-1]["close"]), s["elapsed"])
                    xx, rr = features(bars)
                    tail = predict(models, xx[-1:], rr[-1:])[0][int(d < 0)]
                    if (age > 120 and tail < -5) or (
                        age >= 1200 and (candidate or tail <= 0)
                    ):
                        reason = "Momentum faded"
                        break
                self.stop.wait(2)
                size = b.position()
            b.flatten()
            self.broker = None
            fills = b.fills()
            if (
                not fills
                or sum(
                    int(f["size"]) * (1 if f["side"] == "buy" else -1) for f in fills
                )
                or sum(int(f["size"]) for f in fills) != 2
            ):
                raise RuntimeError("Fill ledger incomplete, check demo account")
            gross = sum(
                float(f["price"]) * b.unit * (1 if f["side"] == "sell" else -1)
                for f in fills
            )
            fees = sum(float(f["commission"]) for f in fills)
            closing = next(
                f for f in fills if f["side"] == ("sell" if side == 1 else "buy")
            )
            saving = (
                0
                if candidate or time.time() - opened >= 1800
                else float(closing["price"]) * b.unit * 0.00059
            )
            standard = (
                fees
                if candidate
                else sum(float(f["price"]) * b.unit * 0.00059 for f in fills)
            )
            self.log(
                f"Order {order['id']} · gross ${gross:+.4f} · exit {closing['price']}"
            )
            self.record(gross, fees, saving, style, reason, standard)
            s["clock"] = None

    def run(self):
        try:
            if self.p["mode"] == "Replay":
                self.replay()
            else:
                self.live()
            self.state["status"] = "Complete"
        except Exception as e:  # noqa: BLE001 - flatten on any worker failure
            self.state["status"] = "Review"
            self.log(f"{type(e).__name__} · {str(e)[:120]}")
            if self.broker:
                try:
                    self.broker.flatten()
                    self.state.update(position="Flat", orders="Check fill ledger")
                    self.log("Flat confirmed · results incomplete")
                except Exception:  # noqa: BLE001 - escalate all reconciliation failures
                    self.log("URGENT · verify position and orders on Delta demo now")
