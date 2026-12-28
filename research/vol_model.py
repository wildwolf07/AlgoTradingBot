"""Walk-forward test: can ML forecast next-24h realised volatility better than fixed rules?

Expanding window, refit every 30 days, 24h embargo so no training label overlaps the
test block. Scored by QLIKE (robust to noisy volatility proxies, Patton 2011)."""
import sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import RidgeCV
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
a = sys.argv[1]; H = 24
d = pd.read_parquet(f"data/{a}_1m.parquet"); d.index = pd.to_datetime(d.time, unit="s")
r5 = np.log(d.close.resample("5min").last().ffill()).diff()
hr = pd.DataFrame({"rv": (r5**2).resample("1h").sum(), "up": (r5.clip(lower=0)**2).resample("1h").sum(),
                   "ret": r5.resample("1h").sum(), "vol": d.volume.resample("1h").sum()})
hr.index += pd.Timedelta("1h")                      # stamped at the time it is known
for n in ("OI", "FUNDING"):
    x = pd.read_parquet(f"data/{n}_{a}_1h.parquet").set_index("time").close.astype(float)
    x.index = pd.to_datetime(x.index, unit="s") + pd.Timedelta("1h"); hr[n] = x.reindex(hr.index).ffill()
L = lambda s: np.log(s + 1e-8)
X = pd.DataFrame({f"rv{w}": L(hr.rv.rolling(w).mean()) for w in (1, 4, 12, 24, 72, 168, 720)})
X["semi"] = (hr.up.rolling(24).sum() / hr.rv.rolling(24).sum()) - .5
for w in (4, 24, 72): X[f"absret{w}"] = hr.ret.rolling(w).sum().abs() / np.sqrt(hr.rv.rolling(w).sum() + 1e-8)
X["volu"] = L(hr.vol.rolling(4).mean()) - L(hr.vol.rolling(168).mean())
X["doi"] = np.log(hr.OI).diff(24); X["fund"] = hr.FUNDING
X["same_hours"] = L(sum(hr.rv.shift(24 * k - H).rolling(H).sum() * 0 + hr.rv.rolling(H).sum().shift(24 * k) for k in (6,)) / H)
wk = X.index.dayofweek.to_numpy(); X["wkend_ahead"] = np.isin((X.index + pd.Timedelta("12h")).dayofweek, (5, 6)).astype(float)
for h in (1, 2): X[f"s{h}"] = np.sin(2*np.pi*h*X.index.hour/24); X[f"c{h}"] = np.cos(2*np.pi*h*X.index.hour/24)
y = L(hr.rv.rolling(H).mean().shift(-H)); ok = X.notna().all(axis=1) & y.notna(); X, y = X[ok], y[ok]
pred = {k: pd.Series(index=y.index, dtype=float) for k in ("trail24", "trail7d", "ridge", "gbm", "blend")}
start = y.index[0] + (y.index[-1] - y.index[0]) * (0.35 if a != "XAUTUSD" else 0.45); t = start
while t < y.index[-1]:
    te = (y.index >= t) & (y.index < t + pd.Timedelta("30D")); tr = y.index < t - pd.Timedelta(hours=H)
    m1 = make_pipeline(StandardScaler(), RidgeCV(np.logspace(-1, 4, 11))).fit(X[tr], y[tr])
    m2 = HistGradientBoostingRegressor(max_iter=150, learning_rate=.04, max_leaf_nodes=8, min_samples_leaf=200, l2_regularization=10, random_state=0).fit(X[tr], y[tr])
    # smearing: correct log-forecast to a variance forecast with training residuals only
    p1, p2 = m1.predict(X[tr]), m2.predict(X[tr]); s = lambda p: np.log(np.mean(np.exp(y[tr] - p)))
    pred["ridge"][te] = m1.predict(X[te]) + s(p1); pred["gbm"][te] = m2.predict(X[te]) + s(p2)
    for k, c in (("trail24", "rv24"), ("trail7d", "rv168")): pred[k][te] = X[c][te] + s(X[c][tr])
    t += pd.Timedelta("30D")
pred["blend"] = (pred["ridge"] + pred["gbm"]) / 2
q = lambda p: (np.exp(y - p) - (y - p) - 1)
base = q(pred["trail24"]).dropna(); print(a, "test hours", len(base), base.index[0].date(), "->", base.index[-1].date())
for k, p in pred.items():
    e = q(p).dropna(); dd = (base - e).resample("1D").mean().dropna()
    nw = dd.std() / np.sqrt(len(dd)) * np.sqrt(3)      # overlap-inflated error
    r2 = 1 - ((y - p).dropna()**2).sum() / ((y[p.notna()] - y[p.notna()].mean())**2).sum()
    print(f"  {k:8s} QLIKE={e.mean():.4f} vs trail24 {100*(1-e.mean()/base.mean()):+5.1f}%  t={dd.mean()/nw if k!='trail24' else 0:5.2f}  R2(log)={r2:.3f}")
pd.DataFrame(pred).assign(y=y).dropna().to_parquet(f"data/{a}_volpred.parquet")
