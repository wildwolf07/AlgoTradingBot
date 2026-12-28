from market import history
from model import features, fit, outcomes, predict


def train(asset):
    rows = history(asset)
    x, r = features(rows)
    y, _ = outcomes(rows, r)
    models = fit(x, y, r, 60 * 1440)
    return rows, models, predict(models, x, r), r, x


if __name__ == "__main__":
    for asset in ("BTCUSD", "ETHUSD"):
        rows, _, p, _, _ = train(asset)
        count = (p.max(axis=1) > 13.8).reshape(-1, 120).sum(axis=1)
        print(
            asset,
            [
                (i, rows[i * 120]["time"], int(count[i]))
                for i in range(720, 900)
                if count[i] > 15
            ][:10],
            flush=True,
        )
