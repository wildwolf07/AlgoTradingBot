"""Keel core maths: grid + option book, its exact worst case, and position sizing.

A grid that buys q every g below its centre and sells q every g above it holds
inventory -q*(level). Its gross P&L obeys the identity
        PnL = q/(2g) * (n*g^2 - D^2)
(n fills, D net move). The first term is harvested movement, the second a short
parabola: the grid is a short-gamma position. Options are the instrument that can
cancel that parabola. `worst_case` evaluates the combined book at every kink of
its piecewise-linear expiry payoff, so the minimum it returns is exact, not sampled.
"""
from __future__ import annotations
from dataclasses import dataclass, field, asdict, replace
from math import erf, exp, floor, log, sqrt, pi

GST = 1.18


@dataclass(frozen=True)
class Costs:
    maker: float = 0.0002 * GST
    taker: float = 0.0005 * GST
    option: float = 0.0001 * GST          # of underlying notional
    option_cap: float = 0.10 * GST        # of premium
    slip: float = 0.0001                  # futures taker slippage
    option_half_spread: float = 0.01      # of premium

    def option_fee(self, spot, premium, qty):
        return min(self.option * spot, self.option_cap * premium) * abs(qty)


@dataclass(frozen=True)
class Leg:
    cp: str          # "C" or "P"
    strike: float
    expiry: int      # unix seconds
    qty: float       # signed, in units of the underlying
    price: float     # premium per unit actually paid / received
    symbol: str = ""

    def payoff(self, x):
        v = max(0.0, x - self.strike) if self.cp == "C" else max(0.0, self.strike - x)
        return self.qty * v


@dataclass(frozen=True)
class Grid:
    center: float
    step: float      # price distance between levels
    levels: int      # per side
    lot: float       # units of underlying per level

    @property
    def low(self): return self.center - self.step * self.levels
    @property
    def high(self): return self.center + self.step * self.levels

    def inventory(self, level: int) -> float:
        """Position once `level` signed steps from centre have filled."""
        return -self.lot * max(-self.levels, min(self.levels, level))

    def open_loss(self, x: float) -> float:
        """Marked P&L at x if price walked straight there (no harvest), <= 0."""
        d = abs(x - self.center)
        j = min(self.levels, floor(d / self.step + 1e-9))
        return -self.lot * (j * d - self.step * j * (j + 1) / 2)


def book_pnl(x: float, grid: Grid | None, legs, inventory=0.0, entry=0.0) -> float:
    """Expiry P&L of a book at price x with zero grid harvest (the pessimistic path)."""
    p = grid.open_loss(x) if grid else 0.0
    p += inventory * (x - entry)
    return p + sum(l.payoff(x) - l.qty * l.price for l in legs)


def worst_case(grid: Grid | None, legs, inventory=0.0, entry=0.0, cap=3.0):
    """(P&L, price) at the worst terminal price in [0, cap*centre]. Exact.

    The payoff is linear between kinks, so only kinks and end points matter. The
    slope beyond the last kink is checked by the end points: an uncovered short
    option or unhedged inventory shows up as a huge loss at x=0 or x=cap*centre.
    """
    ref = grid.center if grid else (entry or (legs[0].strike if legs else 1.0))
    xs = {0.0, cap * ref} | {l.strike for l in legs}
    if grid:
        for i in range(1, grid.levels + 1):
            for s in (-1, 1):
                xs.add(grid.center + s * i * grid.step)
    return min((book_pnl(x, grid, legs, inventory, entry), x) for x in xs)


def _n(x): return 0.5 * (1 + erf(x / sqrt(2)))


def bs(cp: str, s: float, k: float, t: float, vol: float) -> float:
    """Black price with zero carry (crypto dailies: carry is negligible)."""
    if t <= 0 or vol <= 0:
        return max(0.0, s - k) if cp == "C" else max(0.0, k - s)
    v = vol * sqrt(t); d1 = log(s / k) / v + v / 2; d2 = d1 - v
    return s * _n(d1) - k * _n(d2) if cp == "C" else k * _n(-d2) - s * _n(-d1)


def bs_delta(cp, s, k, t, vol):
    if t <= 0 or vol <= 0:
        itm = s > k if cp == "C" else s < k
        return (1.0 if cp == "C" else -1.0) * itm
    d1 = log(s / k) / (vol * sqrt(t)) + vol * sqrt(t) / 2
    return _n(d1) - (cp == "P")


def implied_vol(cp, price, s, k, t):
    intrinsic = max(0.0, s - k) if cp == "C" else max(0.0, k - s)
    if t <= 0 or price <= intrinsic + 1e-9 * s:
        return None
    lo, hi = 1e-3, 8.0
    if bs(cp, s, k, t, hi) < price:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if bs(cp, s, k, t, mid) < price: lo = mid
        else: hi = mid
    return (lo + hi) / 2


def fit_lot(center, step, levels, legs, budget, max_lot, inventory=0.0, entry=0.0):
    """Largest lot for a new grid on top of an existing book, worst case <= budget."""
    ok = lambda lot: worst_case(Grid(center, step, levels, lot), legs, inventory, entry)[0] >= -budget
    if budget <= 0 or not ok(0.0): return 0.0
    if ok(max_lot): return max_lot
    lo, hi = 0.0, max_lot
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def breakout_plan(price, step, levels, legs, inventory, left, max_lot):
    """What to do with the losing futures side after price leaves the grid.

    Closing it all turns the kept option into a trend position, but a snap-back would
    then lose on both. So close only the largest share whose worst case, at every price,
    still fits `left` (loss budget remaining with futures marked at `price`), then add
    the largest new grid that fits too. Returns (inventory to keep, new lot)."""
    for closed in (1.0, .75, .5, .25, 0.0):
        keep = inventory * (1 - closed)
        lot = fit_lot(price, step, levels, legs, left, max_lot, keep, price)
        if lot > 0: return keep, lot
    for closed in (1.0, .75, .5, .25):
        keep = inventory * (1 - closed)
        if worst_case(None, legs, keep, price)[0] >= -left: return keep, 0.0
    return inventory, 0.0      # fully hedged as it stands: holding cannot make it worse
