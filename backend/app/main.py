"""BaySaver API: the URLs the dashboard calls. All logic lives in service.py.

Run from the backend folder:   uvicorn app.main:app --reload
Interactive docs:              http://localhost:8000/docs
"""
from __future__ import annotations

import json
import re
import threading
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .ml import get_models
from .service import Shop

# Every visitor gets a private demo day, so two people (or two judges) clicking at the same
# time never see each other's runs. The browser sends a random id in X-Visitor; requests
# without one (tests, curl) share the "default" shop. Old shops are dropped beyond MAX_SHOPS.
MAX_SHOPS = 8
_shops: "OrderedDict[str, Shop]" = OrderedDict()
_shops_lock = threading.Lock()


def get_shop(x_visitor: str | None = Header(default=None)) -> Shop:
    key = x_visitor if x_visitor and re.fullmatch(r"[A-Za-z0-9_-]{6,40}", x_visitor) else "default"
    with _shops_lock:
        shop = _shops.get(key)
        if shop is not None:
            _shops.move_to_end(key)
            return shop
    shop = Shop()                                   # builds the morning plan: outside the lock
    with _shops_lock:
        shop = _shops.setdefault(key, shop)
        _shops.move_to_end(key)
        while len(_shops) > MAX_SHOPS:
            old = next(k for k in _shops if k != key)
            if any(not r["done"] for r in _shops[old].runs.values()) and len(_shops) <= MAX_SHOPS + 2:
                break                               # don't drop a shop mid-run unless badly over
            _shops.pop(old)
    return shop


def _warm_up():
    """Train the ML models, then play the demo once on a private shop: every plan the
    first visitors need is then already solved (see scheduler.solve's memory)."""
    import time
    get_models()
    if not config.WARM_UP:
        return
    t0 = time.time()
    try:
        w = Shop()
        rid = w.start_run("fast")
        while not w.runs[rid]["done"]:
            time.sleep(0.5)
        w.approve_all()
        for d in list(w.s.decisions):
            if d.status == "awaiting_customer":
                w.customer_reply(d.ro, 1)
        print(f"[warm-up] demo day pre-solved in {time.time() - t0:.0f}s", flush=True)
    except Exception as e:                                       # never block the server
        print(f"[warm-up] skipped: {e}", flush=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _shops.clear()
    _shops["default"] = Shop()
    threading.Thread(target=_warm_up, daemon=True).start()     # off the request path
    yield


app = FastAPI(title="BaySaver API", version="1.0", lifespan=lifespan,
              description="Parts-disruption agent for the dealership service drive")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class RunIn(BaseModel):
    mode: str = Field("auto", pattern="^(auto|fast|test)$",
                      description="auto = AI agent; fast = playbook; test = staged AI mistakes vs real guard rails")


class ReplyIn(BaseModel):
    choice: int = Field(..., ge=1, le=2, description="the digit the customer texted back")


class DecideIn(BaseModel):
    approve: bool


def _guard(fn, *args):
    """Turn our errors into clear HTTP answers instead of a 500."""
    try:
        return fn(*args)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")
    except (ValueError, RuntimeError) as e:
        raise HTTPException(409, str(e))


@app.get("/api/health")
@app.head("/api/health", include_in_schema=False)
def health():
    return {"ok": True}


@app.get("/api/state")
def state(shop: Shop = Depends(get_shop)):
    return shop.snapshot()


@app.post("/api/reset")
def reset(shop: Shop = Depends(get_shop)):
    return _guard(shop.reset)


@app.get("/api/bookings")
def bookings(shop: Shop = Depends(get_shop)):
    return shop.bookings()


@app.get("/api/options/{ro}")
def options(ro: str, shop: Shop = Depends(get_shop)):
    out = shop.options(ro)
    if "error" in out:
        raise HTTPException(409, out["error"])
    return out


@app.get("/api/models")
def models(shop: Shop = Depends(get_shop)):
    return shop.models()


@app.get("/api/results")
def results():
    """The 40-day simulation (pre-computed by app/sim/simulator.py)."""
    f = Path(__file__).resolve().parents[1] / "sim_results.json"
    if not f.exists():
        raise HTTPException(404, "run python -m app.sim.simulator first")
    return json.loads(f.read_text())


@app.post("/api/agent/run")
def start_run(body: RunIn = RunIn(), shop: Shop = Depends(get_shop)):
    return {"run_id": _guard(shop.start_run, body.mode)}


@app.get("/api/agent/run/{run_id}")
def run_status(run_id: str, since: int = 0, shop: Shop = Depends(get_shop)):
    """Poll every ~1 s with since=<next from the last answer> to stream the notebook."""
    return _guard(shop.run_status, run_id, since)


@app.post("/api/customer/{ro}/reply")
def customer_reply(ro: str, body: ReplyIn, shop: Shop = Depends(get_shop)):
    return _guard(shop.customer_reply, ro, body.choice)


@app.post("/api/advisor/approve-all")
def approve_all(shop: Shop = Depends(get_shop)):
    return _guard(shop.approve_all)


@app.get("/api/audit")
def audit(shop: Shop = Depends(get_shop)):
    """Append-only trail of who did what (agent, advisor, customer, system). No phone numbers."""
    return shop.audit()


@app.post("/api/advisor/{ro}/decide")
def advisor_decide(ro: str, body: DecideIn, shop: Shop = Depends(get_shop)):
    return _guard(shop.advisor_decide, ro, body.approve)


# The built dashboard (frontend/dist) is served from the same server in production.
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        return FileResponse(_dist / "index.html")
