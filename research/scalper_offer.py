"""How much do Delta's scalper offers change grid economics? BTC/ETH perps, real minutes.
A fill that reduces inventory closes the most recent opposite lot (LIFO pairing inside the grid;
Delta's own matching of partial closes may differ). Window 30 min.
none: maker 2bp both sides. scalper: closing fee 0 if closed in window.
diwali (BTC only, capped $100/user/month, paid as voucher): opening fee also returned."""
import sys; import numpy as np, pandas as pd
sys.path.insert(0, "."); from keel.sim import bar_path
a, bp = sys.argv[1], float(sys.argv[2]); g = bp / 1e4; F = 2.36; tick = 1e-5
d = pd.read_parquet(f"data/{a}_1m.parquet"); d = d[d.time >= d.time.max() - 540 * 86400]
P = np.log(d[["open", "high", "low", "close"]].to_numpy(float)); W = 1440; days = len(P) // W
rows = []
for k in range(days):
    B = P[k*W:(k+1)*W]; c = B[0, 0]; lvl = 0; stack = []; n = quick = closes = 0; m = 8
    for t, b in enumerate(B.tolist()):
        for x in bar_path(*b):
            while True:
                if x < c + (lvl - 1) * g - tick and lvl > -m: s = 1
                elif x > c + (lvl + 1) * g + tick and lvl < m: s = -1
                else: break
                lvl -= s; n += 1
                if stack and stack[-1][0] != s: closes += 1; quick += t - stack.pop()[1] <= 30
                else: stack.append((s, t))
    D = (B[-1, 3] - c); inv = -lvl; gross = (n * g * g - (lvl * g) ** 2) / (2 * g) + inv * (D - lvl * g)
    rows.append((n, closes, quick, gross * 1e4))
r = np.array(rows, float); n, cl, q, G = r.mean(0); se = r[:, 3].std() / days ** .5
print(f"{a} {bp:3.0f}bp x8: fills/day {n:6.1f} closes {cl:5.1f} within30m {q/max(cl,1e-9):4.0%} | gross {G:7.1f}±{se:.1f} | net: none {G-n*F:7.1f}  scalper {G-(n-q)*F:7.1f}  scalper+cashback {G-(n-2*q)*F:7.1f} bp/lot/day")
