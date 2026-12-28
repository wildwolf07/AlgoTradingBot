"""Three-way comparison on identical 24h cycles (12:00 UTC -> next daily expiry).

basic   fixed 0.5% spacing, 10 levels a side, stop-loss at the budget
smart   forecast-driven range, spacing and size; recentres after a breakout; no options
keel    smart + real option premiums (hourly marks of the actual expired contracts)
All get the same capital, the same inventory cap and the same loss budget. Costs: maker/
taker fees with GST, slippage, funding, option fee and half-spread, taker close at the end.
usage: compare.py ASSET dev|test [json overrides]"""
import json, sys
import numpy as np, pandas as pd
sys.path.insert(0, ".")
from keel.core import *; from keel.planner import *; from keel.sim import *
CAP, BUDGET, C = 10_000.0, 300.0, Costs()
RES = 15.0          # kept back for closing costs

def load(a):
    d = pd.read_parquet(f"data/{a}USD_1m.parquet"); T = d.time.to_numpy(); P = d[["open", "high", "low", "close"]].to_numpy(float)
    f = pd.read_parquet(f"data/FUNDING_{a}USD_1h.parquet").set_index("time").close.astype(float)
    o = pd.read_parquet(f"data/{a}_options_1h.parquet"); o = o[(o.time == o.expiry - 86400) & (o.open > 0)]
    v = pd.read_parquet(f"data/{a}USD_volpred.parquet"); v.index = v.index.as_unit("s").astype("int64")
    return T, P, f, dict(tuple(o.groupby("expiry"))), v

def bars(T, P, a, b):
    i, j = np.searchsorted(T, [a, b]); return T[i:j], P[i:j]

def basic(T, P, tick):
    s = P[0, 0]; g = Grid(s, .005 * s, 10, CAP / s / 10); r = GridRun(g, C, tick); mn = 0.0
    for o, h, l, c in P:
        for x in bar_path(o, h, l, c):
            r.to(x); e = r.equity(x); mn = min(mn, e)
            if e < -BUDGET:
                return r.flatten(x), r, mn, True, 1
    return r.flatten(P[-1, 3]), r, mn, False, 1

def smart(T, P, tick, plan, opts):
    """opts: brk = breakout buffer in steps, flip = keep options after break, maxroll"""
    s = P[0, 0]; legs = plan.legs; done = 0.0; fills = 0; fees = 0.0; mn = 0.0; rolls = 1
    ofee = sum(C.option_fee(s, l.price, l.qty) for l in legs); prem = sum(l.qty * l.price for l in legs)
    g = plan.grid; r = GridRun(g, C, tick)
    for i, (o, h, l_, c) in enumerate(P[:-30]):
        for x in bar_path(o, h, l_, c):
            r.to(x)
        # breakout is judged on the minute close, acted on at that close
        e = done + r.equity(c); mn = min(mn, e)
        if rolls < opts["maxroll"] and abs(r.level) == g.levels and abs(c - g.center) > g.step * (g.levels + opts["brk"]) and i < len(P) - 30:
            rolls += 1; fills += r.fills; fees += r.fees; r.fills = 0; r.fees = 0.0
            if legs:
                left = BUDGET - RES + done + r.equity(c) - ofee
                keep, lot = breakout_plan(c, g.step, g.levels, legs, r.pos, left, plan.grid.lot)
            else:
                keep = 0.0; lot = min(plan.grid.lot, max(0, BUDGET + done + r.equity(c)) / BUDGET * plan.grid.lot)
            r.close_part(r.pos - keep, c); fees += r.fees; done += r.equity(c)
            g = Grid(c, g.step, g.levels, lot); r = GridRun(g, C, tick, keep, c)
            if lot <= 0: r.bid, r.ask = -1.0, float("inf"); rolls = 99
        elif not legs and e < -BUDGET:
            return done + r.flatten(c), fills + r.fills, fees + r.fees, mn, rolls, True, 0.0
    st = P[-30:, 3].mean(); fin = done + r.flatten(st)
    op = sum(l.payoff(st) for l in legs) - prem - ofee
    return fin + op, fills + r.fills, fees + r.fees, mn, rolls, False, op

DEF = dict(brk=.5, maxroll=4, rule="blend", widths=[.9, 1.3, 1.8], levels=[5], structures=["funded", "wings"], short=[.25, .5, .9], ra=.15)
def run(a, part, over={}, D=None):
    O = DEF | over; T, P, F, opt, V = D or load(a); tick = {"BTC": .5, "ETH": .05, "XAUT": .01}[a]
    ex = sorted(e for e in opt if (e - 86400) in V.index); cut = len(ex) // 2
    ex = ex[:cut] if part == "dev" else ex[cut:]; out = []
    S = Settings(widths=tuple(O["widths"]), levels=tuple(O["levels"]), structures=tuple(O["structures"]), short_fracs=tuple(O["short"]), risk_aversion=O["ra"])
    for e in ex:
        t, p = bars(T, P, e - 86400, e)
        if len(p) < 1400: continue
        s = p[0, 0]; sig = float(np.sqrt(np.exp(V.at[e - 86400, O["rule"]]) * 24))
        qs = [Quote(c, k, e, m * (1 - C.option_half_spread), m * (1 + C.option_half_spread)) for c, k, m in zip(opt[e].cp, opt[e].strike, opt[e].open)]
        kp = make_plan(s, sig, qs, BUDGET - RES, CAP, C, S)
        sp = make_plan(s, sig, [], BUDGET, CAP, C, Settings(widths=S.widths, levels=S.levels, structures=("none",), risk_aversion=S.risk_aversion))
        if kp is None or sp is None: continue
        b, br, bm, bs_, _ = basic(t, p, tick); k = smart(t, p, tick, kp, O); n = smart(t, p, tick, sp, O)
        out.append(dict(expiry=e, move=np.log(p[-1, 3] / s) , sigma=sig, basic=b, smart=n[0], keel=k[0], b_fill=br.fills, s_fill=n[1], k_fill=k[1], b_min=bm,
                        b_stop=bs_, s_stop=n[5], opt=k[6], structure=kp.structure, k_worst=kp.worst, rolls=min(k[4], 9), n_legs=len(kp.legs), k_fee=k[2], b_fee=br.fees, k_lot=kp.grid.lot*kp.grid.levels*s))
    return pd.DataFrame(out)

def report(d, name):
    z = d.move / d.sigma; reg = np.select([z.abs() > 1.5, z > .5, z < -.5], ["breakout", "bull", "bear"], "sideways")
    print(f"{name}: {len(d)} cycles  funded {np.mean(d.structure=='funded'):.0%}  keel inventory ${d.k_lot.mean():.0f}  rolls {d.rolls.mean():.2f}")
    print(f"  {'':9s}{'n':>5s} | mean $/day basic smart keel | worst day basic smart keel | fills")
    for r in ("all", "sideways", "bull", "bear", "breakout"):
        x = d if r == "all" else d[reg == r]
        if len(x): print(f"  {r:9s}{len(x):5d} | " + " ".join(f"{x[k].mean():7.1f}" for k in ("basic", "smart", "keel")) + " | " + " ".join(f"{x[k].min():7.0f}" for k in ("basic", "smart", "keel")) + " | " + " ".join(f"{x[k].mean():5.1f}" for k in ("b_fill", "s_fill", "k_fill")))
    print(f"  limit $300: days beyond it  basic {(d.basic < -300).sum()}  smart {(d.smart < -300).sum()}  keel {(d.keel < -300).sum()}   total $ basic {d.basic.sum():.0f} smart {d.smart.sum():.0f} keel {d.keel.sum():.0f}")
    for k in ("basic", "smart"):
        q = d.keel - d[k]; print(f"  keel - {k}: {q.mean():+.2f} $/day t={q.mean()/q.std()*np.sqrt(len(q)):.2f}")

if __name__ == "__main__":
    a, part = sys.argv[1:3]; over = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
    d = run(a, part, over); report(d, f"{a} {part} {over}")
    if part == "test": d.to_parquet(f"data/{a}_test_result.parquet")
