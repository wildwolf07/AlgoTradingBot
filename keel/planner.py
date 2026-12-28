"""Turns a volatility forecast and a live option chain into a complete, sized plan.

Every candidate (range width, level count, option structure) is priced against the
same forecast distribution. The option legs are judged by forecast payoff minus the
premium really quoted, so "is protection worth its cost" is a number, not a rule.
The chosen plan is then sized so its exact worst case fits the loss budget."""
from __future__ import annotations
from dataclasses import dataclass, replace
from math import exp, sqrt
from .core import Costs, Grid, Leg, worst_case, bs

# Quantile nodes of a unit-variance Student-t(4): crypto daily returns are fat-tailed.
from scipy.stats import t as _t
_N = 200
NODES = [_t.ppf((i + .5) / _N, 4) / sqrt(2) for i in range(_N)]


@dataclass(frozen=True)
class Quote:
    cp: str
    strike: float
    expiry: int
    bid: float
    ask: float
    symbol: str = ""


@dataclass(frozen=True)
class Plan:
    grid: Grid
    legs: tuple
    worst: float         # exact worst-case P&L, option costs included
    worst_at: float
    ev: float            # model expected P&L after costs
    cvar: float          # mean of the worst 5% of outcomes
    fills: float         # expected grid fills
    premium: float       # net premium paid (+) or received (-), fees included
    structure: str
    sigma: float
    reason: str = ""


@dataclass(frozen=True)
class Settings:
    widths: tuple = (0.9, 1.3, 1.8)
    levels: tuple = (5,)
    structures: tuple = ("funded", "wings")   # preference order
    short_fracs: tuple = (0.25, 0.5, 0.9)   # how much to sell against the wings; the model picks
    min_step_fee_mult: float = 6.0   # a round trip must earn at least this many maker fees
    risk_aversion: float = 0.15


def _nearest(qs, cp, target, side):
    """Closest listed strike at or beyond target (side=-1 below, +1 above)."""
    c = [q for q in qs if q.cp == cp and (q.strike - target) * side >= 0]
    return min(c, key=lambda q: abs(q.strike - target)) if c else None


def _legs(kind, grid, qs, spot, short_frac):
    if kind == "none":
        return ()
    n = grid.lot * grid.levels
    # Allow the wing up to 0.3 range inside the edge, then prefer the nearest strike.
    slack = 0.3 * (grid.high - grid.center)
    p = _nearest(qs, "P", grid.low + slack, -1); c = _nearest(qs, "C", grid.high - slack, 1)
    if not p or not c:
        return None
    legs = {}
    def add(q, qty):
        legs[(q.cp, q.strike)] = (q, legs.get((q.cp, q.strike), (q, 0))[1] + qty)
    add(p, n); add(c, n)
    if kind == "funded":
        # Sell nearer strikes; each short is covered by an extra unit of the same wing.
        w = (grid.high - grid.center) * 0.45
        sp = _nearest(qs, "P", spot - w, -1); sc = _nearest(qs, "C", spot + w, 1)
        if not sp or not sc or sp.strike <= p.strike or sc.strike >= c.strike:
            return None
        k = n * short_frac
        add(p, k); add(c, k); add(sp, -k); add(sc, -k)
    return tuple(Leg(q.cp, q.strike, q.expiry, qty, q.ask if qty > 0 else q.bid, q.symbol)
                 for q, qty in legs.values() if qty)


def evaluate(grid, legs, spot, sigma, costs, structure, s) -> Plan:
    xs = [spot * exp(sigma * z - sigma * sigma / 2) for z in NODES]
    rng = grid.high - grid.center
    fills = sum(min((x - grid.center) ** 2, rng ** 2) for x in xs) / _N / grid.step ** 2
    harvest = grid.lot * grid.step / 2 * fills
    fee = fills * grid.lot * spot * costs.maker
    ofee = sum(costs.option_fee(spot, l.price, l.qty) for l in legs)
    pnl = sorted(grid.open_loss(x) + harvest - fee - ofee - grid.lot * grid.levels * .5 * spot * costs.taker
                 + sum(l.payoff(x) - l.qty * l.price for l in legs) for x in xs)
    w, at = worst_case(grid, legs) if legs else (pnl[0], xs[0])
    return Plan(grid, legs, w - ofee, at, sum(pnl) / _N, sum(pnl[:_N // 20]) / (_N // 20), fills,
                sum(l.qty * l.price for l in legs) + ofee, structure, sigma)


def make_plan(spot, sigma, quotes, budget, max_notional, costs=Costs(), s=Settings(), center=None):
    """Best plan whose worst case <= budget and whose inventory <= max_notional.

    sigma is the forecast standard deviation of log return to option expiry."""
    best = None
    for kind in s.structures:
        for w in s.widths:
            for m in s.levels:
                step = w * sigma * spot / m
                if step < s.min_step_fee_mult * costs.maker * spot:
                    continue
                g = Grid(center or spot, step, m, 1.0)
                for sf in (s.short_fracs if kind == "funded" else (0,)):
                    legs = _legs(kind, g, quotes, spot, sf)
                    if legs is None:
                        continue
                    p = evaluate(g, legs, spot, sigma, costs, kind, s)
                    k = min(budget / -p.worst, max_notional / (m * spot))
                    # P&L is linear in size, so scale the unit plan
                    score = k * (p.ev + s.risk_aversion * p.cvar) / budget
                    if best is None or score > best[0]:
                        best = (score, k, p)
        if best:
            break          # structures are in order of preference; later ones are fallbacks
    if best is None:
        return None
    _, k, p = best
    return replace(p, grid=replace(p.grid, lot=k), legs=tuple(replace(l, qty=l.qty * k) for l in p.legs),
                   worst=p.worst * k, ev=p.ev * k, cvar=p.cvar * k, premium=p.premium * k)
