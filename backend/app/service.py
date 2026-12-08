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
from .agent import sms
from .agent.state import Session
from .agent.tools import _summary as summarize_option
from .agent.tools import check_upcoming_bookings, find_options, finalize, option_key
from .config import DEALER_NAME, clock
from .data.catalog import BAYS, JOBS, STORES, TECHS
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
                              "lunch_pause": a.get("lunch_pause", False), "walk_in": ro.walk_in})
            board.sort(key=lambda b: (b["bay"], b["start"]))
            stuck = s.stuck()
            applied = [d for d in s.decisions if d.status == "applied"]
            walk = s.walk_ins()
            return {
                "dealer": DEALER_NAME, "now": s.now, "now_label": clock(s.now), "version": s.version,
                "active_run": next((rid for rid, r in self.runs.items() if not r["done"]), None),
                "bays": [{"id": b["id"], "type": b["type"]} for b in BAYS],
                "techs": [{"id": t["id"], "name": t["name"], "skills": t["skills"],
                           "shift": [clock(t["shift"][0]), clock(t["shift"][1])],
                           "lunch": [clock(t["lunch"][0]), clock(t["lunch"][1])]} for t in TECHS],
                "board": board, "blocks": s.plan.get("blocks", []),
                "stuck": stuck, "decisions": [{**d.__dict__, "customer": ros[d.ro].customer, "vehicle": ros[d.ro].vehicle} for d in s.decisions],
                "kpis": {"cars_on_board": len(board), "late_pickups": sum(b["late"] for b in board),
                         "cars_stuck": len(stuck), "decisions_applied": len(applied),
                         "awaiting_customer": sum(d.status == "awaiting_customer" for d in s.decisions),
                         # everyone we texted today (told a new time, or asked to agree), each once
                         "customers_texted": len({d.ro for d in s.decisions if d.message}),
                         "awaiting_advisor": sum(d.status == "awaiting_advisor" for d in s.decisions),
                         "courier_runs": len(s.booked_runs),
                         "true_cost_usd": sum(d.option["true_cost_usd"] for d in applied),
                         "proposed": sum(d.status == "proposed" for d in {x.ro: x for x in s.decisions}.values()),
                         "walk_ins_fitted": len(walk["fitted"]), "walk_in_revenue": walk["revenue"]},
                "walk_ins": {"fitted": walk["fitted"], "waiting": [
                    {"ro": r, "customer": ros[r].customer, "job": JOBS[ros[r].job]["name"],
                     "arrives": clock(ros[r].arrival), "revenue": ros[r].revenue} for r in walk["waiting"]]},
                "approval": s.approval, "sms_live": sms.enabled(),
                "parts_runs": self._runs(),
                "agent_running": any(not r["done"] for r in self.runs.values()),
            }

    def _runs(self) -> list:
        """Courier runs booked today and the parts each one carries."""
        name = {st["id"]: st["name"] for st in STORES}
        runs = {}
        for store, run in sorted(self.s.booked_runs, key=lambda x: x[1]):
            runs[(store, run)] = {"store": name[store], "leaves": clock(run), "parts": []}
        for store, part in self.s.taken:
            key = next((k for k in runs if k[0] == store), None)
            if key:
                runs[key]["parts"].append(part)
        return list(runs.values())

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
    def _latest(self, ro: str, *statuses: str):
        d = next((d for d in reversed(self.s.decisions) if d.ro == ro), None)
        if d is None or d.status not in statuses:
            raise ValueError(f"{ro} isn't {' or '.join(x.replace('_', ' ') for x in statuses)}")
        return d

    def _reprice(self, ro: str, d):
        """The shop may have changed since the decision was proposed: price it again on
        today's state and find the same option (same kind, part and source)."""
        find_options(self.s, ro, pending_ok=True, only_key=d.option["key"])   # just that one: fast
        return next((o for k, o in self.s.last_options[ro].items()
                     if not k.startswith("_") and option_key(o) == d.option["key"] and o.result["ok"]), None)

    def customer_reply(self, ro: str, choice: int) -> dict:
        """The customer answered the SMS. 1 = the recommendation, 2 = talk to an advisor."""
        with self.lock:
            d = self._latest(ro, "awaiting_customer")
            if choice not in (1, 2):
                raise ValueError("reply must be 1 or 2")
            self.s.log("customer", f"replied {choice}", ro)
            if choice == 2:
                d.status = "advisor_callback"
                return {"ro": ro, "status": d.status}
            opt = self._reprice(ro, d)
            if opt is None:
                d.status = "advisor_callback"                 # what we offered no longer stands
                return {"ro": ro, "status": d.status, "why": "the recommended option changed; advisor will call"}
            self.s.apply(ro, opt)
            d.status, d.consent = "applied", "customer_approved"
            d.option = summarize_option(opt)
            self.s.log("system", "applied after customer approval", ro, option=opt.title)
            return {"ro": ro, "status": d.status}

    def advisor_decide(self, ro: str, approve: bool) -> dict:
        """One-tap approve (or reject) of a proposal or an override."""
        with self.lock:
            d = self._latest(ro, "proposed", "awaiting_advisor")
            if not approve:
                d.status = "rejected"                         # the car is stuck again; run the agent
                self.s.log("advisor", "rejected", ro, option=d.option["title"])
                return {"ro": ro, "status": d.status}
            opt = self._reprice(ro, d)
            if opt is None:
                d.status = "rejected"
                self.s.log("system", "approval failed: option no longer valid", ro)
                return {"ro": ro, "status": d.status, "why": "that option is no longer valid"}
            self.s.log("advisor", "approved", ro, option=opt.title)
            out = finalize(self.s, ro, opt, d.reason, decision=d, actor="advisor")
            return {"ro": ro, "status": out["status"]}

    def approve_all(self) -> dict:
        """Approve every pending proposal, earliest decided first."""
        with self.lock:
            latest = {d.ro: d for d in self.s.decisions}          # one entry per car: its newest decision
            pending = [ro for ro, d in latest.items() if d.status == "proposed"]
            return {"results": [self.advisor_decide(ro, True) for ro in pending]}

    def audit(self) -> list:
        with self.lock:
            return list(self.s.audit)
