"""Fit the shipped model on all history: train.py BTC ETH XAUT"""
import pickle, sys; sys.path.insert(0, ".")
from keel.forecast import *
MODELS.mkdir(exist_ok=True)
for a in sys.argv[1:]:
    hr = load_hourly(a); X, y = features(hr), target(hr); ok = X.notna().all(axis=1) & y.notna()
    (MODELS / f"{a}.pkl").write_bytes(pickle.dumps(fit(X[ok], y[ok]))); print(a, ok.sum(), "hours,", (MODELS / f"{a}.pkl").stat().st_size // 1024, "KB")
