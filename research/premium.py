"""Are Delta's daily options rich or cheap? Real marks 24h before expiry vs realised payoff.
Return shown in bp of spot for BUYING one option at mark (before spread and fees)."""
import sys, numpy as np, pandas as pd
sys.path.insert(0, "."); from keel.core import implied_vol
a = sys.argv[1]; o = pd.read_parquet(f"data/{a}_options_1h.parquet")
px = pd.read_parquet(f"data/{a}USD_1m.parquet").set_index("time").close
e = o[o.time == o.expiry - 86400].copy()
e["s"] = px.reindex(e.time, method="ffill").to_numpy()
settle = {x: px.loc[x - 1800:x - 1].mean() for x in e.expiry.unique()}; e["st"] = e.expiry.map(settle)
e = e[(e.open > 0) & e.st.notna()]
e["pay"] = np.where(e.cp == "C", (e.st - e.strike).clip(lower=0), (e.strike - e.st).clip(lower=0))
e["iv"] = [implied_vol(c, p, s, k, 1/365) for c, p, s, k in zip(e.cp, e.open, e.s, e.strike)]
e = e.dropna(subset=["iv"]); e["z"] = np.log(e.strike / e.s) / (e.iv * np.sqrt(1/365))
e["bp"] = (e.pay - e.open) / e.s * 1e4; e["prem"] = e.open / e.s * 1e4; e["half"] = np.where(e.expiry < e.expiry.median(), "1st", "2nd")
print(a, "contracts", len(e), "expiries", e.expiry.nunique(), "median ATM-ish IV", round(e[e.z.abs() < .5].iv.median(), 3))
rv = np.log(e.st / e.s).groupby(e.expiry).first(); iv = e[e.z.abs() < .7].groupby("expiry").iv.median()
print("  implied var / realised var (24h):", round((iv**2/365).sum() / (rv.reindex(iv.index)**2).sum(), 3))
for (cp, b), g in e.groupby(["cp", pd.cut(e.z.abs(), [0, .35, .7, 1.1, 1.6, 2.2, 3.5])], observed=True):
    d = g.groupby("expiry").bp.mean(); h = g.groupby("half").bp.mean()
    print(f"  {cp} |z| {str(b):12s} n={len(d):4d} premium={g.prem.mean():6.1f}bp buyer P&L={d.mean():6.2f}bp t={d.mean()/d.std()*np.sqrt(len(d)):5.2f}  halves {h.get('1st',np.nan):6.2f}/{h.get('2nd',np.nan):6.2f}  worst for seller={-d.max():7.0f}bp")
