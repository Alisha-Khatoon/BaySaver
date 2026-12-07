"""The shop's live state while the agent works: one source of truth.

Every decision the agent commits changes it, so the NEXT car's options are
worked out against the world as it now is:
  * the board (who is in which bay, when) becomes the chosen option's plan,
  * parts taken from a sister store are gone from that store,
  * a borrowed part moves from the lender's reservation to the borrower,
  * a booked courier run can carry more parts for free.

Without this, two cars could both "get" the last part at Store B, and every
transfer would pay for its own courier even when they share one van.
"""
from __future__ import annotations

import copy
import threading
from dataclasses import dataclass, field

import time

from ..config import ADVISOR_APPROVAL, DEMO_DOW, DEMO_NOW, clock
from ..data.generator import build_demo_day
from ..engine.jobs import allocate
from ..engine.live import live_jobs, morning_plan
from ..engine.options import Option


APPROVAL_DEFAULT = ADVISOR_APPROVAL          # tests switch this; the API reads config
_DEMO: dict = {}                             # finished demo mornings, copied per visitor
_DEMO_LOCK = threading.Lock()


@dataclass
class Decision:
    ro: str
    option: dict                  # what was chosen (title, kind, cost, ready time ...)
    status: str                   # applied | awaiting_customer | awaiting_advisor
    consent: str                  # auto | auto_notify | ask
    reason: str                   # why this one (shown to the advisor)
    message: dict | None = None   # SMS to the customer, if any


@dataclass
class Session:
    day: object
    now: int
    dow: int
    jobs: list                    # the live board's jobs (started ones frozen)
    plan: dict                    # the live board
    held: list                    # cars not on the board yet, with why
    reserved: dict                # shelf part -> which car it's promised to
    booked_runs: set = field(default_factory=set)
    decisions: list = field(default_factory=list)
    last_options: dict = field(default_factory=dict)     # ro -> {option id: Option} from find_options
    disruption: dict = field(default_factory=dict)       # ro -> part, for cars on the board but stuck
    taken: list = field(default_factory=list)            # (store, part) used by decisions today
    version: int = 0                                     # +1 on every change to the shop
    finished: dict = field(default_factory=dict)         # jobs already done by `now` (kept for the board)
    approval: str = ADVISOR_APPROVAL                     # every_change | overrides_only
    audit: list = field(default_factory=list)            # who did what, when (no phone numbers)

    def log(self, actor: str, action: str, ro: str | None = None, **detail) -> None:
        """Append-only audit trail: agent, advisor, customer and system actions."""
        self.audit.append({"at": clock(self.now), "t": round(time.time(), 1), "actor": actor,
                           "action": action, "ro": ro, **detail})

    @classmethod
    def demo(cls, now: int = DEMO_NOW, approval: str | None = None) -> "Session":
        """The demo morning: planned at 7:00, now it's 9:05 and Sarah's pads are missing.
        Built once, then copied: a new visitor's day is ready instantly."""
        key = (now, approval or APPROVAL_DEFAULT)
        with _DEMO_LOCK:
            if key not in _DEMO:
                _DEMO[key] = cls._build_demo(now, approval)
            return copy.deepcopy(_DEMO[key])

    @classmethod
    def _build_demo(cls, now: int, approval: str | None) -> "Session":
        day = copy.deepcopy(build_demo_day())
        jobs, held, reserved, morning = morning_plan(day)
        s = cls(day, now, DEMO_DOW, live_jobs(jobs, morning, now), morning, held, reserved)
        s.finished = {rid: a for rid, a in morning["assignments"].items() if a["end"] <= now}
        s.disruption["RO-1043"] = "BP-220"         # found at diagnosis: no free pads on the shelf
        s.approval = approval or APPROVAL_DEFAULT
        # Same-day requests (walk-ins and call-ins) are optional jobs: the scheduler fits them
        # into idle gaps only if no promise breaks. They appear on the board at the next re-plan.
        walk, _, _ = allocate(day, now, include_walk_ins=True)
        s.jobs += [j for j in walk if day.ros[j.id].walk_in]
        s.log("system", "stall detected", "RO-1043", part="BP-220")
        return s

    # --- what's stuck -----------------------------------------------------------
    def stuck(self) -> list[dict]:
        out = []
        for rid, part in self.disruption.items():
            if not self._decided(rid):
                ro = self.day.ros[rid]
                out.append({"ro": rid, "customer": ro.customer, "vehicle": ro.vehicle, "part": part,
                            "why": "part not free on our shelf", "on_lift": True, "safety": ro.safety,
                            "promised": clock(ro.promised)})
        for h in self.held:
            if not self._decided(h["ro"]):
                ro = self.day.ros[h["ro"]]
                out.append({"ro": h["ro"], "customer": ro.customer, "vehicle": ro.vehicle,
                            "part": ro.parts[0], "why": "; ".join(h["reasons"]), "on_lift": False,
                            "safety": ro.safety, "promised": clock(ro.promised)})
        return out

    def part_for(self, rid: str) -> str | None:
        """The part a car is waiting for, decided or not (for customer replies, advisors)."""
        if rid in self.disruption:
            return self.disruption[rid]
        h = next((h for h in self.held if h["ro"] == rid), None)
        return self.day.ros[rid].parts[0] if h else None

    def walk_ins(self) -> dict:
        """Same-day requests: which are fitted today, which are still waiting."""
        ros = self.day.ros
        req = [j.id for j in self.jobs if ros[j.id].walk_in]
        on = [r for r in req if r in self.plan["assignments"]]
        return {"fitted": on, "waiting": [r for r in req if r not in on],
                "revenue": sum(ros[r].revenue for r in on)}

    def _decided(self, rid: str) -> bool:
        return any(d.ro == rid and d.status != "rejected" for d in self.decisions)

    # --- commit a decision ----------------------------------------------------------
    def apply(self, ro_id: str, opt: Option) -> None:
        """Make the chosen option real: new board, stock moved, courier booked."""
        r = opt.result
        if ro_id in {h["ro"] for h in self.held}:
            self.held = [h for h in self.held if h["ro"] != ro_id]
        self.jobs = live_jobs(r["jobs"], r["plan"], self.now)
        self.plan = r["plan"]
        inv = self.day.inventory
        if opt.courier:
            store, run = opt.courier
            self.booked_runs.add((store, run))
            inv[store][opt.part] -= 1
            self.taken.append((store, opt.part))
        if opt.kind == "ALT_SHELF":
            inv["MAIN"][opt.part] -= 1
        if opt.borrow_from:                                   # the lender's part now comes by courier
            self.reserved[opt.borrow_from].remove(opt.for_part)
            self.reserved.setdefault(ro_id, []).append(opt.for_part)
        self.disruption.pop(ro_id, None)
        self.version += 1
