import math, random
from keel.core import *

def walk(grid, moves):
    """Brute-force ledger for a path of unit level steps."""
    cash = pos = 0.0; lvl = 0; n = 0
    for m in moves:
        new = lvl + m
        if abs(new) <= grid.levels:
            price = grid.center + new * grid.step
            # moving down fills the buy at the new level; moving up fills a sell
            qty = -m * grid.lot; cash -= qty * price; pos += qty; n += 1
        lvl = new
    return cash, pos, lvl, n

def test_identity_matches_ledger():
    r = random.Random(1); g = Grid(100, 1, 1000, 2)
    for _ in range(200):
        cash, pos, lvl, n = walk(g, [r.choice((-1, 1)) for _ in range(400)])
        x = g.center + lvl * g.step
        assert math.isclose(cash + pos * x, g.lot / (2 * g.step) * (n * g.step**2 - (x - g.center)**2), abs_tol=1e-6)

def test_open_loss_is_straight_line_ledger():
    g = Grid(100, 1, 5, 2)
    for lvl in range(-12, 13):
        cash, pos, l, _ = walk(g, [int(math.copysign(1, lvl))] * abs(lvl))
        x = 100 + lvl
        assert math.isclose(cash + pos * x, g.open_loss(x), abs_tol=1e-9)

def test_worst_case_is_exact_and_bounded_only_with_full_wings():
    g = Grid(100, 1, 5, 2)
    full = [Leg("P", 94, 0, 10, .5), Leg("C", 106, 0, 10, .5)]
    w, x = worst_case(g, full)
    brute = min(book_pnl(i / 100, g, full) for i in range(0, 30001))
    assert math.isclose(w, brute, abs_tol=1e-9)
    assert w > -80
    assert worst_case(g, full[:1])[0] < -1000      # missing call wing
    assert worst_case(g, [])[0] < -900

def test_naked_short_is_caught():
    assert worst_case(None, [Leg("C", 100, 0, -1, 5)])[0] < -100

def test_iv_roundtrip_and_parity():
    for cp in "CP":
        assert abs(implied_vol(cp, bs(cp, 100, 103, .01, .6), 100, 103, .01) - .6) < 1e-6
    assert math.isclose(bs("C", 100, 103, .01, .6) - bs("P", 100, 103, .01, .6), -3, abs_tol=1e-9)

from keel.planner import make_plan, Quote, Settings
from keel.sim import GridRun
import pytest

def chain(s=100_000, iv=.5, t=1/365, sp=.01):
    out = []
    for k in range(90_000, 110_001, 500):
        cp = "P" if k < s else "C"; v = bs(cp, s, k, t, iv)
        out.append(Quote(cp, k, 0, v * (1 - sp), v * (1 + sp)))
    return out

@pytest.mark.parametrize("kind", ["wings", "funded"])
@pytest.mark.parametrize("sigma", [.012, .025, .04])
def test_every_plan_respects_budget_at_any_price(kind, sigma):
    p = make_plan(100_000, sigma, chain(), 50, 1e9, s=Settings(structures=(kind,)))
    assert p and p.structure == kind
    assert min(book_pnl(x, p.grid, p.legs) for x in range(0, 300_000, 97)) >= -50 - 1e-6

def test_sim_matches_identity():
    r = random.Random(3); g = Grid(100, 1, 10_000, 1); run = GridRun(g, Costs(0, 0, 0, 0, 0, 0), 0)
    x = 100.0
    for _ in range(5000):
        x += r.choice((-1, 1)); run.to(x + 1e-9 * (1 if x > g.center + run.level else -1))
    assert math.isclose(run.equity(x), .5 * (run.fills - (x - 100) ** 2), abs_tol=1e-4)

from keel.core import breakout_plan
def test_breakout_action_never_breaks_budget():
    r = random.Random(5); n = 0
    for _ in range(300):
        p = make_plan(100_000, r.uniform(.012, .04), chain(iv=r.uniform(.3, .9)), 300, 10_000)
        if not p: continue
        g = p.grid; up = r.choice((-1, 1)); x = g.center + up * g.step * (g.levels + .5); inv = g.inventory(up * g.levels)
        pnl = g.open_loss(x); left = 300 + pnl
        keep, lot = breakout_plan(x, g.step, g.levels, p.legs, inv, left, g.lot); n += 1
        ng = Grid(x, g.step, g.levels, lot) if lot else None
        assert pnl + min(book_pnl(y, ng, p.legs, keep, x) for y in range(0, 300_000, 500)) >= -300.01
    assert n > 200
