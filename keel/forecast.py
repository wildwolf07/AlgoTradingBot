"""Volatility forecaster: shared features, training, and live inference."""
from __future__ import annotations
import pickle, time
from pathlib import Path
import numpy as np, pandas as pd

MODELS = Path(__file__).resolve().parents[1] / "models"
H = 24
_L = lambda s: np.log(s + 1e-8)


def hourly(close5, vol5, oi=None, funding=None):
    """5-minute close/volume series (time index at bar open) -> hourly table stamped when known."""
    r = np.log(close5.ffill()).diff()
    hr = pd.DataFrame({"rv": (r**2).resample("1h").sum(), "up": (r.clip(lower=0)**2).resample("1h").sum(),
                       "ret": r.resample("1h").sum(), "vol": vol5.resample("1h").sum()})
    hr.index += pd.Timedelta("1h")
    for n, x in (("OI", oi), ("FUNDING", funding)):
        x = x.copy(); x.index = x.index + pd.Timedelta("1h"); hr[n] = x.reindex(hr.index).ffill()
    return hr


def features(hr):
    X = pd.DataFrame({f"rv{w}": _L(hr.rv.rolling(w).mean()) for w in (1, 4, 12, 24, 72, 168, 720)})
    X["semi"] = hr.up.rolling(24).sum() / hr.rv.rolling(24).sum() - .5
    for w in (4, 24, 72): X[f"absret{w}"] = hr.ret.rolling(w).sum().abs() / np.sqrt(hr.rv.rolling(w).sum() + 1e-8)
    X["volu"] = _L(hr.vol.rolling(4).mean()) - _L(hr.vol.rolling(168).mean())
    X["doi"] = np.log(hr.OI).diff(24); X["fund"] = hr.FUNDING
    X["same_hours"] = _L(hr.rv.rolling(H).sum().shift(24 * 6) / H)     # same weekday window, last week
    X["wkend_ahead"] = np.isin((X.index + pd.Timedelta("12h")).dayofweek, (5, 6)).astype(float)
    for h in (1, 2): X[f"s{h}"] = np.sin(2*np.pi*h*X.index.hour/24); X[f"c{h}"] = np.cos(2*np.pi*h*X.index.hour/24)
    return X


def target(hr): return _L(hr.rv.rolling(H).mean().shift(-H))


def load_hourly(asset, data="data"):
    ts = lambda d: d.set_index(pd.to_datetime(d.time, unit="s"))
    d = ts(pd.read_parquet(f"{data}/{asset}USD_1m.parquet")).resample("5min")
    s = lambda n: ts(pd.read_parquet(f"{data}/{n}_{asset}USD_1h.parquet")).close.astype(float)
    return hourly(d.close.last(), d.volume.sum(), s("OI"), s("FUNDING"))


def fit(X, y):
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import RidgeCV
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    ms = [make_pipeline(StandardScaler(), RidgeCV(np.logspace(-1, 4, 11))),
          HistGradientBoostingRegressor(max_iter=150, learning_rate=.04, max_leaf_nodes=8, min_samples_leaf=200, l2_regularization=10, random_state=0)]
    out = []
    for m in ms:
        m.fit(X, y); out.append((m, float(np.log(np.mean(np.exp(y - m.predict(X)))))))
    return out


def predict(models, X): return np.mean([m.predict(X) + s for m, s in models], axis=0)


class Forecaster:
    """Live 24h volatility forecast; falls back to the 7-day average if inputs are missing."""
    def __init__(self, asset):
        self.asset = asset
        self.models = pickle.loads((MODELS / f"{asset}.pkl").read_bytes())   # our own file, shipped in the repo

    async def daily_vol(self, pub):
        """(forecast daily sigma, plain trailing-24h sigma, used_ai)"""
        now = int(time.time()); sym = self.asset + "USD"; c5 = []
        for k in range(6, 0, -1):
            c5 += await pub.candles(sym, "5m", now - k * 6 * 86400, now - (k - 1) * 6 * 86400)
        ser = lambda rows, col: pd.Series({pd.Timestamp(x["time"], unit="s"): float(x[col] or 0) for x in rows}).sort_index()
        oi = await pub.candles("OI:" + sym, "1h", now - 4 * 86400, now); fu = await pub.candles("FUNDING:" + sym, "1h", now - 4 * 86400, now)
        hr = hourly(ser(c5, "close"), ser(c5, "volume"), ser(oi, "close"), ser(fu, "close"))
        hr = hr[hr.index <= pd.Timestamp(now, unit="s")]            # drop the unfinished hour
        X = features(hr).iloc[[-1]]; trail = float(np.sqrt(np.exp(X.rv24.iloc[0]) * 24))
        if X.isna().any(axis=None):
            return float(np.sqrt(hr.rv.tail(168).mean() * 24)), trail, False
        return float(np.sqrt(np.exp(predict(self.models, X)[0]) * 24)), trail, True
