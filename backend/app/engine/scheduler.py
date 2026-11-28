"""Bay + technician scheduling with Google OR-Tools CP-SAT.

Given the jobs still to do today, choose a bay, a technician and a start time
for each, so that no hard rule is broken and the plan is as good as possible.
"""
from __future__ import annotations

import time
from dataclasses import dataclass

from ortools.sat.python import cp_model

from ..config import DAY_MINUTES, EXPRESS_MAX_MINUTES, SOLVER_TIME_LIMIT_S

# Objective weights: how much the solver cares about each thing.
W_LATE_PER_MIN = 20        # every minute past a promised pickup
W_WALKIN_REWARD = 8        # per $ of walk-in revenue fitted into the day
W_MOVE_BAY = 60            # moving a job to a different bay than planned
W_SHIFT_PER_MIN = 2        # moving a job earlier/later than planned
W_MISSING_JOB = 10_000     # a customer job that can't be fitted today at all


@dataclass
class Job:
    id: str
    duration: int
    skill: str
    release: int                   # can't start before this (car or part arrival)
    promised: int
    mandatory: bool = True         # customer jobs: yes | walk-ins: optional
    revenue: int = 0
    fixed: dict | None = None      # {"bay", "tech", "start"}: work already under way
    prev_bay: str | None = None    # where the current plan has it (for stability)
    prev_start: int | None = None


@dataclass
class Block:
    """Time a bay is unavailable, e.g. lowering and parking a stalled car."""
    bay: str
    start: int
    end: int
    label: str


def _express_ok(job: Job) -> bool:
    return job.skill == "maintenance" and job.duration <= EXPRESS_MAX_MINUTES


def solve(jobs: list[Job], bays: list[dict], techs: list[dict], now: int,
          blocks: list[Block] | None = None, time_limit: float = SOLVER_TIME_LIMIT_S) -> dict:
    t0 = time.perf_counter()
    m = cp_model.CpModel()
    H = DAY_MINUTES
    blocks = blocks or []
    bay_ivs = {b["id"]: [] for b in bays}
    tech_ivs = {t["id"]: [] for t in techs}
    for bl in blocks:
        bay_ivs[bl.bay].append(m.NewFixedSizeIntervalVar(bl.start, bl.end - bl.start, f"block_{bl.bay}_{bl.start}"))

    V, cost = {}, []
    for j in jobs:
        # 1) Work already under way is fixed: it only occupies its bay and tech.
        if j.fixed:
            s, b, t = j.fixed["start"], j.fixed["bay"], j.fixed["tech"]
            iv = m.NewFixedSizeIntervalVar(s, j.duration, f"fixed_{j.id}")
            bay_ivs[b].append(iv)
            tech_ivs[t].append(iv)
            V[j.id] = {"fixed": True, "bay": b, "tech": t, "start": s, "end": s + j.duration}
            continue

        earliest = max(now, j.release)
        if earliest + j.duration > H:            # can't fit before closing
            V[j.id] = {"impossible": True}
            if j.mandatory:
                cost.append(W_MISSING_JOB)
            continue

        # 2) Decision variables for this job.
        present = m.NewBoolVar(f"present_{j.id}")       # is it scheduled today?
        start = m.NewIntVar(earliest, H - j.duration, f"start_{j.id}")
        end = m.NewIntVar(earliest + j.duration, H, f"end_{j.id}")
        m.Add(end == start + j.duration)

        # 3) Exactly one bay (express bays only for short maintenance).
        in_bay = {}
        for b in bays:
            if b["type"] == "express" and not _express_ok(j):
                continue
            lit = m.NewBoolVar(f"{j.id}_in_{b['id']}")
            bay_ivs[b["id"]].append(m.NewOptionalIntervalVar(start, j.duration, end, lit, f"iv_{j.id}_{b['id']}"))
            in_bay[b["id"]] = lit
        m.Add(sum(in_bay.values()) == present)

        # 4) Exactly one qualified technician, inside their shift.
        by_tech = {}
        for t in techs:
            if j.skill not in t["skills"]:
                continue
            lit = m.NewBoolVar(f"{j.id}_by_{t['id']}")
            tech_ivs[t["id"]].append(m.NewOptionalIntervalVar(start, j.duration, end, lit, f"it_{j.id}_{t['id']}"))
            shift_start, shift_end = t["shift"]
            m.Add(start >= shift_start).OnlyEnforceIf(lit)
            m.Add(end <= shift_end).OnlyEnforceIf(lit)
            by_tech[t["id"]] = lit
        m.Add(sum(by_tech.values()) == present)

        # 5) Objective terms.
        late = m.NewIntVar(0, H, f"late_{j.id}")
        m.Add(late >= end - j.promised).OnlyEnforceIf(present)
        cost += [W_LATE_PER_MIN * late, end]
        if j.mandatory:
            cost.append(W_MISSING_JOB * (1 - present))
        else:
            cost.append(-W_WALKIN_REWARD * j.revenue * present)
        if j.prev_bay in in_bay:
            cost.append(W_MOVE_BAY * (1 - in_bay[j.prev_bay]))
            for b, lit in in_bay.items():                 # warm start from the current plan
                m.AddHint(lit, int(b == j.prev_bay))
        if j.prev_start is not None:
            shift = m.NewIntVar(0, H, f"shift_{j.id}")
            m.AddAbsEquality(shift, start - j.prev_start)
            cost.append(W_SHIFT_PER_MIN * shift)
            m.AddHint(start, min(max(j.prev_start, earliest), H - j.duration))
        m.AddHint(present, 1)
        V[j.id] = {"present": present, "start": start, "end": end, "bays": in_bay, "techs": by_tech}

    # 6) The two physical rules: no double-booked bay, no double-booked tech.
    for ivs in bay_ivs.values():
        m.AddNoOverlap(ivs)
    for ivs in tech_ivs.values():
        m.AddNoOverlap(ivs)
    m.Minimize(sum(cost))

    # Deterministic search: same inputs -> same plan (important for a live demo).
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 8
    solver.parameters.interleave_search = True
    solver.parameters.max_deterministic_time = time_limit
    solver.parameters.max_time_in_seconds = time_limit * 3
    solver.parameters.random_seed = 7
    status = solver.Solve(m)
    ms = round((time.perf_counter() - t0) * 1000)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": "infeasible", "assignments": {}, "unscheduled": [j.id for j in jobs], "ms": ms, "blocks": []}

    assignments, unscheduled = {}, []
    for j in jobs:
        v = V[j.id]
        if v.get("fixed"):
            assignments[j.id] = {k: v[k] for k in ("bay", "tech", "start", "end")} | {"fixed": True}
        elif v.get("impossible") or not solver.Value(v["present"]):
            unscheduled.append(j.id)
        else:
            assignments[j.id] = {
                "bay": next(b for b, lit in v["bays"].items() if solver.Value(lit)),
                "tech": next(t for t, lit in v["techs"].items() if solver.Value(lit)),
                "start": solver.Value(v["start"]), "end": solver.Value(v["end"]),
            }
    return {"status": "optimal" if status == cp_model.OPTIMAL else "feasible",
            "assignments": assignments, "unscheduled": unscheduled, "ms": ms,
            "blocks": [bl.__dict__ for bl in blocks]}
