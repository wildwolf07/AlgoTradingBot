# Keel

A grid bot for Delta Exchange that protects itself with options. Built for the Delta Exchange x IIT Madras hackathon, Problem 1. Start with [the one-page note](docs/NOTE.md).

## Run it
Python 3.13.
```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env          # optional: demo account key; without it, paper mode works
.venv/bin/uvicorn keel.server:app --port 8000
```
Open http://localhost:8000. Orders can only go to Delta's **demo** API; the address is fixed in `keel/exchange.py`.

**Hosting:** Delta accepts API keys only from whitelisted Indian IP addresses, so use a server in India with a static IP. A `Dockerfile` is included. Set `KEEL_PIN` on any public link.

## Tests
```
.venv/bin/python -m pytest -q tests
```

## Reproduce the results
```
mkdir -p data
python research/fetch_perps.py                       # 1-minute candles, open interest, funding
python research/fetch_options.py BTC 7               # expired option prices (about 30 min; also ETH, XAUT)
python research/vol_model.py BTCUSD                  # walk-forward volatility forecasts
python research/compare.py BTC test                  # three-way comparison
```
Rules for the test are in [docs/PROTOCOL.md](docs/PROTOCOL.md).

| Path | What it is |
|---|---|
| `keel/core.py` | Grid and option maths, exact worst case |
| `keel/planner.py` | Chooses and sizes the plan |
| `keel/bot.py` | Live bot |
| `keel/exchange.py`, `keel/market.py` | Delta clients and market reading |
| `research/` | Every experiment, including the ones that failed |

Not financial advice. Demo account only.
