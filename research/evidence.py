"""Summarise the frozen test half into docs/evidence.json (read by the app)."""
import json, numpy as np, pandas as pd
out = {}
for a in ("BTC", "ETH", "XAUT"):
    d = pd.read_parquet(f"data/{a}_test_result.parquet"); z = d.move / d.sigma
    reg = np.select([z.abs() > 1.5, z > .5, z < -.5], ["breakout", "bullish", "bearish"], "sideways"); T = pd.to_datetime(d.expiry, unit="s")
    row = lambda x: {"days": len(x), **{k: round(float(x[k].mean()), 1) for k in ("basic", "smart", "keel")}}
    out[a] = {"from": str(T.min().date()), "to": str(T.max().date()), "all": row(d), **{r: row(d[reg == r]) for r in ("sideways", "bullish", "bearish", "breakout")},
              "worst": {k: round(float(d[k].min())) for k in ("basic", "smart", "keel")}, "breaches": {k: int((d[k] < -300).sum()) for k in ("basic", "smart", "keel")},
              "fills": {"basic": round(d.b_fill.mean(), 1), "smart": round(d.s_fill.mean(), 1), "keel": round(d.k_fill.mean(), 1)}}
json.dump(out, open("docs/evidence.json", "w"), indent=1); print({a: (v["from"], v["to"], v["breaches"]) for a, v in out.items()})
