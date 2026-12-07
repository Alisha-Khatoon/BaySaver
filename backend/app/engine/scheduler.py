"""Bay + technician scheduling with Google OR-Tools CP-SAT.

Given the jobs still to do today, choose a bay, a technician and a start time
for each, so that no hard rule is broken and the plan is as good as possible.

Two ideas keep it fast as dealerships get bigger:
  * Bays of the same type are identical, so the solver only decides how many
    lifts are busy at each moment (a "pool", AddCumulative). Exact bay numbers
    are handed out afterwards (_number_bays), which is quick and always works.
  * Technicians are NOT identical (skills, shifts, lunches), so each one keeps
    a personal timeline (optional intervals + AddNoOverlap).
"""
from __future__ import annotations

import copy
import hashlib
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from ..config import DAY_MINUTES, EXPRESS_MAX_MINUTES, SCHEDULER_POLICY, SOLVER_TIME_LIMIT_S, SOLVER_WORKERS
from ..data.catalog import LUNCH_MINUTES
from .greedy import elapsed, greedy_plan

# Objective weights: how much the solver cares about each thing (score points, not $).
W_LATE_PER_MIN = 20        # every minute past a promised pickup
W_WALKIN_REWARD = 8        # per $ of walk-in revenue fitted into the day
W_MOVE_POOL = 60           # moving a job between lift and express lanes vs current plan
W_SHIFT_PER_MIN = 2        # moving a job earlier/later than planned
W_MISSING_JOB = 10_000     # a customer job that can't be fitted today at all

# Scale control: each job only considers its K best-fit technicians (always
# including the one the quick plan picked). Keeps the model growing linearly
# with dealership size instead of jobs x techs.
MAX_TECH_OPTIONS = 6


@dataclass
class Job:
    id: str
    duration: int
    skill: str
    release: int                   # can't start before this (car or part arrival)
    promised: int
    mandatory: bool = True         # customer jobs: yes | walk-ins: optional
    revenue: int = 0
    fixed: dict | None = None      # {"bay", "tech", "start", ["end"]}: work already under way
    prev_bay: str | None = None    # where the current plan has it (for stability)
    prev_start: int | None = None
    prev_tech: str | None = None   # with prev_start: lets a re-plan start from the live plan


@dataclass
class Block:
    """Time a bay is unavailable, e.g. lowering and parking a stalled car."""
    bay: str
    start: int
    end: int
    label: str


def _express_ok(job: Job) -> bool:
    return job.skill == "maintenance" and job.duration <= EXPRESS_MAX_MINUTES


# --- memory of past answers ---------------------------------------------------------------
# The solver is deterministic (fixed workers, budget counted in work, not seconds): the same
# jobs, bays, blocks and time give the same plan. Every visitor starts from the same demo
# morning, so remembering answers makes repeat steps instant with identical results.
_CACHE: "OrderedDict[str, dict]" = OrderedDict()
_CACHE_MAX = 3000
_cache_lock = threading.Lock()
cache_stats = {"hits": 0, "misses": 0}


def solve(jobs: list[Job], bays: list[dict], techs: list[dict], now: int,
          blocks: list[Block] | None = None, time_limit: float = SOLVER_TIME_LIMIT_S,
          policy: str = SCHEDULER_POLICY) -> dict:
    key = hashlib.sha1(repr((jobs, bays, techs, now, blocks or [], time_limit, policy)).encode()).hexdigest()
    with _cache_lock:
        hit = _CACHE.get(key)
        if hit is not None:
            _CACHE.move_to_end(key)
            cache_stats["hits"] += 1
            return copy.deepcopy(hit)
    out = _solve(jobs, bays, techs, now, blocks, time_limit, policy)
    with _cache_lock:
        cache_stats["misses"] += 1
        _CACHE[key] = copy.deepcopy(out)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
    return out


def _solve(jobs: list[Job], bays: list[dict], techs: list[dict], now: int,
           blocks: list[Block] | None = None, time_limit: float = SOLVER_TIME_LIMIT_S,
           policy: str = SCHEDULER_POLICY) -> dict:
    t0 = time.perf_counter()
    m = cp_model.CpModel()
    H = DAY_MINUTES
    blocks = blocks or []
    bay_type = {b["id"]: b["type"] for b in bays}
    pools = sorted({b["type"] for b in bays})                       # "express", "lift"
    capacity = {p: sum(1 for b in bays if b["type"] == p) for p in pools}
    pool_ivs = {p: [] for p in pools}
    tech_ivs = {t["id"]: [] for t in techs}
    for bl in blocks:                                               # a blocked bay = one less in its pool
        pool_ivs[bay_type[bl.bay]].append(m.NewFixedSizeIntervalVar(bl.start, bl.end - bl.start, f"blk_{bl.bay}"))

    start_plan = greedy_plan(jobs, bays, techs, now, blocks, _express_ok)
    start_plan.update(_live_plan(jobs, techs, bay_type, now))      # re-plan: trust the current plan
    load = {t["id"]: 0 for t in techs}                  # minutes each tech got in the quick plan
    for g in start_plan.values():
        load[g["tech"]] += g["end"] - g["start"]
    V, cost, late_terms, missing_terms = {}, [], [], []
    for j in jobs:
        # 1) Work already under way is fixed: it only occupies its bay and tech.
        if j.fixed:
            s, b, t = j.fixed["start"], j.fixed["bay"], j.fixed["tech"]
            e = j.fixed.get("end", s + j.duration)                  # may include a lunch pause
            iv = m.NewFixedSizeIntervalVar(s, e - s, f"fixed_{j.id}")
            pool_ivs[bay_type[b]].append(iv)
            tech_ivs[t].append(iv)
            V[j.id] = {"fixed": True, "bay": b, "tech": t, "start": s, "end": e}
            continue

        earliest = max(now, j.release)
        if earliest + j.duration > H:                               # can't fit before closing
            V[j.id] = {"impossible": True}
            if j.mandatory:
                missing_terms.append(1)
            continue

        # 2) Decision variables. Elapsed time = work time, +30 min if the tech's
        #    lunch falls in the middle (car waits on the lift, then work resumes).
        present = m.NewBoolVar(f"present_{j.id}")
        start = m.NewIntVar(earliest, H - j.duration, f"start_{j.id}")
        end = m.NewIntVar(earliest + j.duration, H, f"end_{j.id}")
        pauses = m.NewBoolVar(f"pauses_{j.id}")
        size = m.NewIntVar(j.duration, j.duration + LUNCH_MINUTES, f"size_{j.id}")
        m.Add(size == j.duration + LUNCH_MINUTES * pauses)
        m.Add(end == start + size)

        # 3) Exactly one bay pool (express lane only for short maintenance).
        in_pool = {}
        for p in pools:
            if p == "express" and not _express_ok(j):
                continue
            lit = m.NewBoolVar(f"{j.id}_in_{p}")
            pool_ivs[p].append(m.NewOptionalIntervalVar(start, size, end, lit, f"iv_{j.id}_{p}"))
            in_pool[p] = lit
        m.Add(sum(in_pool.values()) == present)

        # 4) Exactly one qualified technician, inside their shift, around their lunch.
        by_tech, pause_lits, lunch_lits = {}, [], {}
        for t in _candidate_techs(j, techs, start_plan.get(j.id), load):
            lit = m.NewBoolVar(f"{j.id}_by_{t['id']}")
            tech_ivs[t["id"]].append(m.NewOptionalIntervalVar(start, size, end, lit, f"it_{j.id}_{t['id']}"))
            shift_start, shift_end = t["shift"]
            m.Add(start >= shift_start).OnlyEnforceIf(lit)
            m.Add(end <= shift_end).OnlyEnforceIf(lit)
            if t.get("lunch"):
                ls, le = t["lunch"]
                # With this tech the job is before lunch, after lunch, or spans it.
                pre, post, span = (m.NewBoolVar(f"{j.id}_{t['id']}_{k}") for k in ("pre", "post", "span"))
                m.Add(pre + post + span == lit)
                m.Add(end <= ls).OnlyEnforceIf(pre)
                m.Add(start >= le).OnlyEnforceIf(post)
                m.Add(start < ls).OnlyEnforceIf(span)
                m.Add(end > le).OnlyEnforceIf(span)
                pause_lits.append(span)
                lunch_lits[t["id"]] = (pre, post, span, ls)
            by_tech[t["id"]] = lit
        m.Add(sum(by_tech.values()) == present)
        m.Add(pauses == sum(pause_lits))                            # +30 only if chosen tech pauses

        # 5) Objective terms.
        late = m.NewIntVar(0, H, f"late_{j.id}")
        m.Add(late >= end - j.promised).OnlyEnforceIf(present)
        late_terms.append(late)
        cost.append(end)                                            # tiny tie-break: finish earlier
        if j.mandatory:
            missing_terms.append(1 - present)
        else:
            cost.append(-W_WALKIN_REWARD * j.revenue * present)
        prev_pool = bay_type.get(j.prev_bay)
        if prev_pool in in_pool:
            cost.append(W_MOVE_POOL * (1 - in_pool[prev_pool]))
        if j.prev_start is not None:
            shift = m.NewIntVar(0, H, f"shift_{j.id}")
            m.AddAbsEquality(shift, start - j.prev_start)
            cost.append(W_SHIFT_PER_MIN * shift)
        V[j.id] = {"present": present, "start": start, "end": end, "pauses": pauses, "size": size,
                   "late": late, "pools": in_pool, "techs": by_tech, "lunch": lunch_lits,
                   "duration": j.duration, "promised": j.promised}

    # Warm start: hint every variable from the quick plan, so the solver begins from a legal plan.
    for jid, v in V.items():
        if v.get("fixed") or v.get("impossible"):
            continue
        g = start_plan.get(jid)
        m.AddHint(v["present"], int(g is not None))
        if g is None:
            continue
        paused = g["end"] - g["start"] > v["duration"]
        for var, val in ((v["start"], g["start"]), (v["end"], g["end"]), (v["pauses"], int(paused)),
                         (v["size"], g["end"] - g["start"]), (v["late"], max(0, g["end"] - v["promised"]))):
            m.AddHint(var, val)
        for p, lit in v["pools"].items():
            m.AddHint(lit, int(p == g["pool"]))
        for t, lit in v["techs"].items():
            m.AddHint(lit, int(t == g["tech"]))
        for t, (pre, post, span, ls) in v["lunch"].items():
            chosen = t == g["tech"]
            m.AddHint(pre, int(chosen and not paused and g["end"] <= ls))
            m.AddHint(post, int(chosen and not paused and g["end"] > ls))
            m.AddHint(span, int(chosen and paused))

    # 6) The physical rules: never more cars than bays in a pool; never double-book a tech.
    for p in pools:
        m.AddCumulative(pool_ivs[p], [1] * len(pool_ivs[p]), capacity[p])
    for ivs in tech_ivs.values():
        m.AddNoOverlap(ivs)

    total_late, total_missing = sum(late_terms), sum(missing_terms)
    full = W_MISSING_JOB * total_missing + W_LATE_PER_MIN * total_late + sum(cost)
    if policy == "promise_first":
        # Stage 1 (60% of the time box): protect promises. Only missing jobs and lateness count.
        # If it reaches 0 late it stops at once: nothing can beat zero.
        solver = _solver(time_limit * 0.6)
        m.Minimize(W_MISSING_JOB * total_missing + total_late)
        status = solver.Solve(m)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            # Lock that in, then optimise everything else (walk-ins, stability).
            m.Add(total_missing <= int(solver.Value(total_missing)))
            m.Add(total_late <= int(solver.Value(total_late)))
            _hint_from(m, solver, V)
            solver = _solver(time_limit * 0.4)                      # stage 2: the remaining 40%
            m.Minimize(full)
            status = solver.Solve(m)
    else:
        solver = _solver(time_limit)
        m.Minimize(full)
        status = solver.Solve(m)

    ms = round((time.perf_counter() - t0) * 1000)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return _greedy_result(jobs, bays, blocks, start_plan, ms, policy)

    assignments, unscheduled = {}, []
    for j in jobs:
        v = V[j.id]
        if v.get("fixed"):
            assignments[j.id] = {k: v[k] for k in ("bay", "tech", "start", "end")} | {"fixed": True}
        elif v.get("impossible") or not solver.Value(v["present"]):
            unscheduled.append(j.id)
        else:
            assignments[j.id] = {
                "pool": next(p for p, lit in v["pools"].items() if solver.Value(lit)),
                "tech": next(t for t, lit in v["techs"].items() if solver.Value(lit)),
                "start": solver.Value(v["start"]), "end": solver.Value(v["end"]),
                "lunch_pause": bool(solver.Value(v["pauses"])),
            }
    _number_bays(assignments, bays, blocks, {j.id: j.prev_bay for j in jobs})
    return {"status": "optimal" if status == cp_model.OPTIMAL else "feasible",
            "assignments": assignments, "unscheduled": unscheduled, "ms": ms,
            "blocks": [bl.__dict__ for bl in blocks], "policy": policy,
            "total_late_min": int(solver.Value(total_late)) if late_terms else 0}


def _live_plan(jobs: list[Job], techs: list[dict], bay_type: dict, now: int) -> dict:
    """Jobs that already sit in the live plan, still in the future, as a start plan.
    If any piece of it is no longer legal the solver simply repairs it."""
    tech = {t["id"]: t for t in techs}
    plan = {}
    for j in jobs:
        if j.fixed or j.prev_start is None or j.prev_tech not in tech or j.prev_bay not in bay_type:
            continue
        s = max(j.prev_start, now, j.release)
        e = elapsed(s, j.duration, tech[j.prev_tech])
        if e is not None and j.skill in tech[j.prev_tech]["skills"]:
            plan[j.id] = {"start": s, "end": e, "tech": j.prev_tech, "pool": bay_type[j.prev_bay]}
    return plan


def _candidate_techs(job: Job, techs: list[dict], greedy_pick: dict | None, load: dict) -> list[dict]:
    """Qualified techs, best fit first: on shift when the job can start, then the
    least busy (spare capacity), then specialists before generalists. Keep the top K,
    always including the tech the quick plan used."""
    qualified = [t for t in techs if job.skill in t["skills"]]
    def fit(t):
        on_shift = t["shift"][0] <= job.release < t["shift"][1]
        return (not on_shift, load[t["id"]], len(t["skills"]), t["id"])
    ranked = sorted(qualified, key=fit)[:MAX_TECH_OPTIONS]
    if greedy_pick and all(t["id"] != greedy_pick["tech"] for t in ranked):
        ranked.append(next(t for t in qualified if t["id"] == greedy_pick["tech"]))
    return ranked


def _greedy_result(jobs, bays, blocks, start_plan, ms, policy) -> dict:
    """Safety net: the solver found nothing in its time box, so use the quick plan."""
    assignments = {j.id: dict(start_plan[j.id], lunch_pause=False) for j in jobs if j.id in start_plan}
    for j in jobs:
        if j.fixed:
            assignments[j.id] = dict(j.fixed, end=j.fixed.get("end", j.fixed["start"] + j.duration), fixed=True)
    _number_bays(assignments, bays, blocks, {j.id: j.prev_bay for j in jobs})
    late = sum(max(0, assignments[j.id]["end"] - j.promised) for j in jobs if j.id in assignments)
    return {"status": "greedy_fallback", "assignments": assignments,
            "unscheduled": [j.id for j in jobs if j.id not in assignments], "ms": ms,
            "blocks": [bl.__dict__ for bl in blocks], "policy": policy, "total_late_min": late}


def _number_bays(assignments: dict, bays: list[dict], blocks: list[Block], prev_bay: dict) -> None:
    """Give each job a real bay number inside its pool.

    Fast path: walk jobs in start order and put each in a bay that is free for its
    whole slot, preferring its previous bay (fewer cars shuffled). Bays can be busy
    in the future (a car pinned to B3 from 9:05, a block), so we check real busy
    times, not just "free since". If the fast path ever gets stuck, an exact
    assignment (tiny CP-SAT model with fixed times) finds the numbering, which
    always exists because the solver kept every pool within its bay count.
    """
    busy = {b["id"]: [] for b in bays}
    for bl in blocks:
        busy[bl.bay].append((bl.start, bl.end))
    for a in assignments.values():
        if a.get("fixed"):
            busy[a["bay"]].append((a["start"], a["end"]))
    free = lambda bay, s, e: all(e <= b0 or s >= b1 for b0, b1 in busy[bay])
    todo = sorted((a["start"], rid) for rid, a in assignments.items() if not a.get("fixed"))
    placed = {}
    for _, rid in todo:
        a = assignments[rid]
        options = [b["id"] for b in bays if b["type"] == a["pool"] and free(b["id"], a["start"], a["end"])]
        if not options:
            _number_bays_exact(assignments, bays, blocks)
            return
        bay = prev_bay.get(rid) if prev_bay.get(rid) in options else options[0]
        placed[rid] = bay
        busy[bay].append((a["start"], a["end"]))
    for rid, bay in placed.items():
        assignments[rid]["bay"] = bay


def _number_bays_exact(assignments: dict, bays: list[dict], blocks: list[Block]) -> None:
    m = cp_model.CpModel()
    per_bay = {b["id"]: [] for b in bays}
    for bl in blocks:
        per_bay[bl.bay].append(m.NewFixedSizeIntervalVar(bl.start, bl.end - bl.start, "blk"))
    pick = {}
    for rid, a in assignments.items():
        if a.get("fixed"):
            per_bay[a["bay"]].append(m.NewFixedSizeIntervalVar(a["start"], a["end"] - a["start"], rid))
            continue
        lits = {}
        for b in bays:
            if b["type"] == a["pool"]:
                lit = m.NewBoolVar(f"{rid}_{b['id']}")
                per_bay[b["id"]].append(m.NewOptionalFixedSizeIntervalVar(a["start"], a["end"] - a["start"], lit, rid))
                lits[b["id"]] = lit
        m.AddExactlyOne(lits.values())
        pick[rid] = lits
    for ivs in per_bay.values():
        m.AddNoOverlap(ivs)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    if solver.Solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError("bay numbering impossible: the plan breaks a bay limit")
    for rid, lits in pick.items():
        assignments[rid]["bay"] = next(b for b, lit in lits.items() if solver.Value(lit))


def _solver(time_limit: float) -> cp_model.CpSolver:
    """Deterministic search: same inputs -> same plan (important for a live demo)."""
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = SOLVER_WORKERS
    solver.parameters.interleave_search = True
    solver.parameters.max_deterministic_time = time_limit
    # The budget is counted in "deterministic time" (work done), not seconds, so a slow
    # CPU gets the same answer, just later. The wall-clock cap is only a runaway guard.
    solver.parameters.max_time_in_seconds = time_limit * 30
    solver.parameters.random_seed = 7
    return solver


def _hint_from(m: cp_model.CpModel, solver: cp_model.CpSolver, V: dict) -> None:
    """Start stage 2 from the stage-1 answer so it never begins from scratch."""
    m.ClearHints()
    for v in V.values():
        if v.get("fixed") or v.get("impossible"):
            continue
        for var in [v["present"], v["start"], v["pauses"], *v["pools"].values(), *v["techs"].values()]:
            m.AddHint(var, solver.Value(var))
