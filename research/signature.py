"""Does price mean-revert at grid scale? (measured against a proper null)

Exact identity for a grid with log spacing g and unit lot per level:
    gross PnL = (n g^2 - D^2) / (2g)      n = level fills, D = net move in the window
For any martingale E[n g^2] = E[D^2], so gross EV is zero before fees.
Bars are walked open -> near extreme -> far extreme -> close so intrabar touches
count. Bar-path assumptions and overshoot bias the raw number, so we compare it
with the same bars under random sign flips (reversion/trend destroyed, volatility
clustering and all biases kept). real - null is the actual reversion edge."""
import sys
import numpy as np, pandas as pd

def grid_day_pnl(R, g):
    """R: days x points of log price relative to day start."""
    lvl = np.zeros(len(R)); n = np.zeros(len(R))
    for x in R.T:
        m = np.trunc((x - lvl) / g + np.sign(x - lvl) * 1e-9)
        n += np.abs(m); lvl += m * g
    # inventory is -lvl/g; marking at the true final price adds the residual term
    r = R[:, -1] - lvl
    return (n * g * g - lvl ** 2) / (2 * g) - lvl / g * r, n

def path(o, h, l, c, sgn):
    up = c >= o
    first, second = np.where(up, l, h), np.where(up, h, l)
    P = np.stack([o * 0, first - o, second - o, c - o], -1) * sgn[..., None]
    gap = np.zeros_like(o); gap[:, 1:] = (o[:, 1:] - c[:, :-1]) * sgn[:, 1:]
    start = np.cumsum(gap, 1); start[:, 1:] += np.cumsum(P[:, :-1, 3], 1)
    return (start[..., None] + P).reshape(len(o), -1)

a, fee = sys.argv[1], float(sys.argv[2]); W = 1440; rng = np.random.default_rng(7)
d = pd.read_parquet(f"data/{a}_1m.parquet"); k = len(d) // W
o, h, l, c = (np.log(d[x].to_numpy()[:k * W]).reshape(k, W) for x in ("open", "high", "low", "close"))
real = path(o, h, l, c, np.ones((k, W)))
nulls = [path(o, h, l, c, rng.choice([-1., 1.], (k, W))) for _ in range(6)]
out = [f"{a} days={k}  (bp of one lot per day)"]
for bp in (10, 20, 30, 50, 80, 120):
    g = bp / 1e4; x, n = grid_day_pnl(real, g); x = x * 1e4
    z = np.mean([grid_day_pnl(N, g)[0] for N in nulls], 0) * 1e4
    e = x - z; se = e.std() / np.sqrt(k)
    out.append(f"  g={bp:3d} fills={n.mean():6.1f} real={x.mean():8.1f} null={z.mean():8.1f} edge={e.mean():7.1f} (t={e.mean()/se:5.2f}) "
               f"fees={n.mean()*fee:6.1f} net_edge={e.mean()-n.mean()*fee:7.1f} p1={np.percentile(x,1):8.0f}")
print("\n".join(out))
