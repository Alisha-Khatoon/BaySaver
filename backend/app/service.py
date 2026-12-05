"""The shop as the API sees it: one live session, agent runs, and human actions.

Everything the dashboard needs goes through here, so main.py stays a thin
list of URLs. Three kinds of things happen:
  * looking:  snapshot(), bookings(), options(), models()
  * the agent: start_run() in a background thread; the dashboard polls
               run_status(since=n) to show the notebook live, step by step
  * people:    customer_reply() (the SMS "1" / "2"), advisor_decide()
A lock keeps a snapshot from being taken halfway through a decision.
"""
from __future__ import annotations

import threading
import uuid

from .agent import agent
from .agent.state import Session
from .agent.tools import check_upcoming_bookings, find_options
from .config import DEALER_NAME, clock
from .data.catalog import BAYS, JOBS, TECHS
from .ml import get_models

TECH_NAME = {t["id"]: t["name"] for t in TECHS}


class Shop:
    def __init__(self):
        self.lock = threading.RLock()
        self.runs: dict[str, dict] = {}
        self.reset()

    # --- session --------------------------------------------------------------------
    def reset(self) -> dict:
        with self.lock:
            if any(not r["done"] for r in self.runs.values()):
                raise RuntimeError("an agent run is in progress")
            self.s = Session.demo()
            self.runs = {}
            return self.snapshot()

    def snapshot(self) -> dict:
        """Everything the dashboard draws, in one call."""
        with self.lock:
            s = self.s
            ros = s.day.ros
            board = []
            for rid, a in {**s.finished, **s.plan["assignments"]}.items():   # done today + still to do
                ro = ros[rid]
                status = ("done" if a["end"] <= s.now else
                          "in_progress" if a["start"] <= s.now else "upcoming")
                board.append({"ro": rid, "customer": ro.customer, "vehicle": ro.vehicle,
                              "job": JOBS[ro.job]["name"], "bay": a["bay"], "tech": TECH_NAME[a["tech"]],
                              "start": a["start"], "end": a["end"], "start_label": clock(a["start"]),
                              "end_label": clock(a["end"]), "promised_label": clock(ro.promised),
                              "late": a["end"] > ro.promised, "status": status, "waiter": ro.waiter,
                              "lunch_pause": a.get("lunch_pause", False)})
            board.sort(key=lambda b: (b["bay"], b["start"]))
            stuck = s.stuck()
            applied = [d for d in s.decisions if d.status == "applied"]
            return {
                "dealer": DEALER_NAME, "now": s.now, "now_label": clock(s.now), "version": s.version,
                "bays": [{"id": b["id"], "type": b["type"]} for b in BAYS],
                "techs": [{"id": t["id"], "name": t["name"], "skills": t["skills"],
                           "shift": [clock(t["shift"][0]), clock(t["shift"][1])],
                           "lunch": [clock(t["lunch"][0]), clock(t["lunch"][1])]} for t in TECHS],
                "board": board, "blocks": s.plan.get("blocks", []),
                "stuck": stuck, "decisions": [d.__dict__ for d in s.decisions],
                "kpis": {"cars_on_board": len(board), "late_pickups": sum(b["late"] for b in board),
                         "cars_stuck": len(stuck), "decisions_applied": len(applied),
                         "awaiting_customer": sum(d.status == "awaiting_customer" for d in s.decisions),
                         "awaiting_advisor": sum(d.status == "awaiting_advisor" for d in s.decisions),
                         "courier_runs": len(s.booked_runs),
                         "true_cost_usd": sum(d.option["true_cost_usd"] for d in applied)},
                "agent_running": any(not r["done"] for r in self.runs.values()),
            }

    # --- looking ---------------------------------------------------------------------
    def bookings(self) -> dict:
        with self.lock:
            return check_upcoming_bookings(self.s)

    def options(self, ro: str) -> dict:
        """What-if view for one stuck car (the agent would see exactly this)."""
        with self.lock:
            return find_options(self.s, ro)

    @staticmethod
    def models() -> dict:
        eta, likely = get_models()
        return {"eta": eta.report | {"method": "XGBoost quantile" if eta.use_trees else "lookup table"},
                "likely_parts": likely.report | {"uses_make": likely.use_make}}

    # --- the agent ----------------------------------------------------------------------
    def start_run(self, mode: str = "auto") -> str:
        with self.lock:
            if any(not r["done"] for r in self.runs.values()):
                raise RuntimeError("an agent run is already in progress")
            if not self.s.stuck():
                raise RuntimeError("nothing is stuck: reset the demo first")
            rid = uuid.uuid4().hex[:8]
            trace = agent.Trace()
            run = {"id": rid, "mode": mode, "trace": trace, "done": False, "result": None, "error": None}
            self.runs[rid] = run

        def work():
            try:
                run["result"] = agent.run(self.s, mode=mode, trace=trace)
            except Exception as e:                       # never leave the dashboard spinning
                run["error"] = f"{type(e).__name__}: {e}"
            finally:
                run["done"] = True

        threading.Thread(target=work, daemon=True).start()
        return rid

    def run_status(self, rid: str, since: int = 0) -> dict:
        run = self.runs.get(rid)
        if run is None:
            raise KeyError(rid)
        steps = run["trace"].steps
        out = {"id": rid, "mode": run["mode"], "done": run["done"], "error": run["error"],
               "next": len(steps), "steps": steps[since:]}
        if run["done"] and run["result"]:
            r = run["result"]
            out["result"] = {k: r.get(k) for k in ("driver", "summary", "agent_notes", "fallback_reason", "ms")}
        return out

    # --- people ------------------------------------------------------------------------
    def _latest(self, ro: str, status: str):
        d = next((d for d in reversed(self.s.decisions) if d.ro == ro), None)
        if d is None or d.status != status:
            raise ValueError(f"{ro} isn't {status.replace('_', ' ')}")
        return d

    def customer_reply(self, ro: str, choice: int) -> dict:
        """The customer answered the SMS. 1 = the recommendation, 2 = talk to an advisor."""
        with self.lock:
            d = self._latest(ro, "awaiting_customer")
            if choice == 2:
                d.status = "advisor_callback"
                return {"ro": ro, "status": d.status}
            if choice != 1:
                raise ValueError("reply must be 1 or 2")
            fresh = find_options(self.s, ro, pending_ok=True)  # the shop may have changed since the SMS
            opts = self.s.last_options[ro]
            best = opts.get("_best")
            if best is None or best.title != d.option["title"]:
                d.status = "advisor_callback"                 # what we offered no longer stands
                return {"ro": ro, "status": d.status, "why": "the recommended option changed; advisor will call"}
            self.s.apply(ro, best)
            d.status, d.consent = "applied", "customer_approved"
            d.option = next(o for o in fresh["options"] if o["id"] == best.id)
            return {"ro": ro, "status": d.status}

    def advisor_decide(self, ro: str, approve: bool) -> dict:
        """An advisor approves or rejects an override the agent proposed."""
        with self.lock:
            d = self._latest(ro, "awaiting_advisor")
            if not approve:
                d.status = "rejected"                         # the car is stuck again; run the agent
                return {"ro": ro, "status": d.status}
            find_options(self.s, ro, pending_ok=True)         # re-price on today's state
            opt = next((o for k, o in self.s.last_options[ro].items()
                        if not k.startswith("_") and o.title == d.option["title"] and o.result["ok"]), None)
            if opt is None:
                d.status = "rejected"
                return {"ro": ro, "status": d.status, "why": "that option is no longer valid"}
            self.s.apply(ro, opt)
            d.status = "applied"
            return {"ro": ro, "status": d.status}
