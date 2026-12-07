"""BaySaver API: the URLs the dashboard calls. All logic lives in service.py.

Run from the backend folder:   uvicorn app.main:app --reload
Interactive docs:              http://localhost:8000/docs
"""
from __future__ import annotations

import json
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .ml import get_models
from .service import Shop

shop: Shop | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global shop
    shop = Shop()
    threading.Thread(target=get_models, daemon=True).start()   # train ML once, off the request path
    yield


app = FastAPI(title="BaySaver API", version="1.0", lifespan=lifespan,
              description="Parts-disruption agent for the dealership service drive")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class RunIn(BaseModel):
    mode: str = Field("auto", pattern="^(auto|fast)$", description="auto = AI agent; fast = playbook")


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
def state():
    return shop.snapshot()


@app.post("/api/reset")
def reset():
    return _guard(shop.reset)


@app.get("/api/bookings")
def bookings():
    return shop.bookings()


@app.get("/api/options/{ro}")
def options(ro: str):
    out = shop.options(ro)
    if "error" in out:
        raise HTTPException(409, out["error"])
    return out


@app.get("/api/models")
def models():
    return shop.models()


@app.get("/api/results")
def results():
    """The 40-day simulation (pre-computed by app/sim/simulator.py)."""
    f = Path(__file__).resolve().parents[1] / "sim_results.json"
    if not f.exists():
        raise HTTPException(404, "run python -m app.sim.simulator first")
    return json.loads(f.read_text())


@app.post("/api/agent/run")
def start_run(body: RunIn = RunIn()):
    return {"run_id": _guard(shop.start_run, body.mode)}


@app.get("/api/agent/run/{run_id}")
def run_status(run_id: str, since: int = 0):
    """Poll every ~1 s with since=<next from the last answer> to stream the notebook."""
    return _guard(shop.run_status, run_id, since)


@app.post("/api/customer/{ro}/reply")
def customer_reply(ro: str, body: ReplyIn):
    return _guard(shop.customer_reply, ro, body.choice)


@app.post("/api/advisor/approve-all")
def approve_all():
    return _guard(shop.approve_all)


@app.get("/api/audit")
def audit():
    """Append-only trail of who did what (agent, advisor, customer, system). No phone numbers."""
    return shop.audit()


@app.post("/api/advisor/{ro}/decide")
def advisor_decide(ro: str, body: DecideIn):
    return _guard(shop.advisor_decide, ro, body.approve)


# The built dashboard (frontend/dist) is served from the same server in production.
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        return FileResponse(_dist / "index.html")
