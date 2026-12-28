"""Web server: one page, a small JSON API, keys only ever on this side."""
from __future__ import annotations
import asyncio, hmac, json, os
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .bot import Bot, Config
from .exchange import DemoBroker, DEMO, PaperBroker, Public

ROOT = Path(__file__).resolve().parents[1]


def load_env():
    p = ROOT / ".env"
    for line in p.read_text().splitlines() if p.exists() else []:
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"'))


load_env()
KEY, SECRET, PIN = (os.environ.get(k, "") for k in ("DELTA_DEMO_KEY", "DELTA_DEMO_SECRET", "KEEL_PIN"))
S = {"bots": {}, "tasks": {}}


@asynccontextmanager
async def life(app):
    S["live"], S["demo"] = Public(), Public(DEMO); yield
    for b in S["bots"].values(): b.stop_flag = True
    if S["tasks"]: await asyncio.wait(S["tasks"].values(), timeout=60)     # close positions before exit


app = FastAPI(title="Keel", lifespan=life)


class Start(BaseModel):
    asset: str = "BTC"
    capital: float = 2000
    max_loss: float = 100
    leverage: float = 3
    hours: float = 24
    paper: bool = False


def pin(x_pin: str = Header("")):
    """Optional PIN so strangers on a public link cannot trade the demo account."""
    if PIN and not hmac.compare_digest(x_pin.encode(), PIN.encode()): raise HTTPException(401, "Wrong PIN")


@app.get("/api/status")
async def status():
    return {"demo_ready": bool(KEY and SECRET), "pin": bool(PIN)}


@app.post("/api/start", dependencies=[Depends(pin)])
async def start(q: Start):
    try: cfg = Config(q.asset, q.capital, q.max_loss, q.leverage, q.hours).check()
    except ValueError as e: raise HTTPException(422, str(e))
    if not q.paper and not (KEY and SECRET): raise HTTPException(409, "No demo key on the server yet. Use paper mode, or add the key to .env.")
    running = [b for b in S["bots"].values() if b.state not in ("done", "error")]
    if not q.paper and any(b.br.name == DemoBroker.name for b in running):
        raise HTTPException(409, "A demo-account session is already running. Stop it first: two bots on one account would mix positions.")
    if len(running) >= 20: raise HTTPException(503, "Too many sessions running. Try again soon.")
    b = Bot(cfg, PaperBroker(S["demo"]) if q.paper else DemoBroker(KEY, SECRET), S["live"], S["demo"])
    S["bots"][b.sid] = b; S["tasks"][b.sid] = asyncio.create_task(b.run())
    return {"sid": b.sid}


def get(sid):
    if sid not in S["bots"]: raise HTTPException(404, "No such session")
    return S["bots"][sid]


@app.get("/api/session/{sid}")
async def session(sid: str): return get(sid).view()


@app.post("/api/session/{sid}/stop", dependencies=[Depends(pin)])
async def stop(sid: str):
    get(sid).stop_flag = True
    return {"ok": True}


@app.get("/api/evidence")
async def evidence():
    p = ROOT / "docs" / "evidence.json"
    return json.loads(p.read_text()) if p.exists() else {}


@app.get("/")
async def index(): return FileResponse(ROOT / "web" / "index.html")
