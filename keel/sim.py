"""One-cycle grid simulator on real minute bars. Same rules for every variant.

Fills are conservative: a resting order fills only when price trades THROUGH its
level by one tick. Bars are walked open -> near extreme -> far extreme -> close."""
from __future__ import annotations
from dataclasses import dataclass, field
from .core import Costs, Grid


@dataclass
class Result:
    pnl: float = 0.0
    fills: int = 0
    fees: float = 0.0
    funding: float = 0.0
    option_pnl: float = 0.0
    min_equity: float = 0.0
    stopped: bool = False
    rolls: int = 0
    log: list = field(default_factory=list)


class GridRun:
    """Ledger for a grid with inventory; used per range within a cycle."""
    def __init__(self, grid: Grid, costs: Costs, tick: float, pos=0.0, price=0.0):
        self.g, self.c, self.tick = grid, costs, tick
        self.level = 0; self.cash = -pos * price; self.pos = pos; self.fills = 0; self.fees = 0.0
        self._set()

    def close_part(self, qty, x):
        """Close qty (signed like pos) at market."""
        px = x * (1 - self.c.slip) if qty > 0 else x * (1 + self.c.slip)
        f = abs(qty) * px * self.c.taker
        self.cash += qty * px - f; self.fees += f; self.pos -= qty

    def _set(self):
        g, L = self.g, self.level
        self.bid = g.center + (L - 1) * g.step if L > -g.levels else -1.0
        self.ask = g.center + (L + 1) * g.step if L < g.levels else float("inf")

    def to(self, x):
        g = self.g
        while x < self.bid - self.tick or x > self.ask + self.tick:
            buy = x < self.bid
            p = self.bid if buy else self.ask
            q = g.lot if buy else -g.lot
            f = g.lot * p * self.c.maker
            self.cash -= q * p + f; self.pos += q; self.fees += f; self.fills += 1
            self.level += -1 if buy else 1
            self._set()

    def equity(self, x): return self.cash + self.pos * x

    def flatten(self, x):
        px = x * (1 - self.c.slip) if self.pos > 0 else x * (1 + self.c.slip)
        f = abs(self.pos) * px * self.c.taker
        self.cash += self.pos * px - f; self.fees += f; self.pos = 0.0
        return self.cash


def bar_path(o, h, l, c):
    return (o, l, h, c) if c >= o else (o, h, l, c)
