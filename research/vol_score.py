import sys, numpy as np, pandas as pd
for a in sys.argv[1:]:
    try: d = pd.read_parquet(f"data/{a}_volpred.parquet")
    except FileNotFoundError: print(a, "pending"); continue
    q = lambda p: np.exp(d.y - p) - (d.y - p) - 1
    b = q(d.trail24); print(a, "hours", len(d), d.index[0].date(), d.index[-1].date())
    for k in d.columns.drop("y"):
        e = q(d[k]); x = (b - e).resample("1D").mean().dropna(); se = x.std() / np.sqrt(len(x)) * np.sqrt(3)
        print(f"  {k:8s} QLIKE {e.mean():.4f}  vs trail24 {100*(1-e.mean()/b.mean()):+5.1f}%  t={0 if k=='trail24' else x.mean()/se:5.2f}  R2 {1-((d.y-d[k])**2).sum()/((d.y-d.y.mean())**2).sum():.3f}")
