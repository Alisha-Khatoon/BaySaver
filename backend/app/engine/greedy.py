"""A fast, simple plan used as the solver's starting point and as a safety net.

How a service manager would do it by hand: take jobs in order of urgency
(earliest promise first) and give each one the earliest slot where a qualified
tech and a bay of the right type are both free. Runs in milliseconds even for
hundreds of jobs. Never optimal, but always gives the solver a valid start, and
if the solver runs out of time we still have a legal plan to show.
"""
from __future__ import annotations

from ..config import DAY_MINUTES
from ..data.catalog import LUNCH_MINUTES


def elapsed(start: int, duration: int, tech: dict) -> int | None:
    """End time for this tech starting at `start`, or None if it breaks a rule."""
    s0, s1 = tech["shift"]
    if start < s0:
        return None
    end = start + duration
    if tech.get("lunch"):
        ls, le = tech["lunch"]
        if ls <= start < le:                     # can't start during lunch
            return None
        if start < ls and end > ls:              # runs into lunch -> pause 30 min
            end += LUNCH_MINUTES
    return end if end <= min(s1, DAY_MINUTES) else None


def _overlaps(busy: list[tuple[int, int]], s: int, e: int) -> bool:
    return any(s < b1 and b0 < e for b0, b1 in busy)


def greedy_plan(jobs, bays: list[dict], techs: list[dict], now: int, blocks=(), express_ok=None) -> dict:
    """Try a few job orders (each takes milliseconds) and keep the best plan."""
    n_quals = {j.id: sum(j.skill in t["skills"] for t in techs) for j in jobs}
    orders = [
        lambda j: (not j.mandatory, j.promised, j.release),                       # most urgent first
        lambda j: (not j.mandatory, j.promised - j.release - j.duration),         # least slack first
        lambda j: (not j.mandatory, n_quals[j.id], -j.duration),                  # hardest to staff first
        lambda j: (not j.mandatory, -j.duration, j.promised),                     # biggest first
    ]
    def score(plan):
        missing = sum(1 for j in jobs if j.mandatory and not j.fixed and j.id not in plan)
        late = sum(max(0, plan[j.id]["end"] - j.promised) for j in jobs if j.id in plan)
        return missing * 10_000 + late
    return min((_one_pass(jobs, bays, techs, now, blocks, express_ok, key) for key in orders), key=score)


def _one_pass(jobs, bays, techs, now, blocks, express_ok, order_key) -> dict:
    tech_busy = {t["id"]: [] for t in techs}
    pool_busy = {b["type"]: [] for b in bays}
    capacity = {p: sum(1 for b in bays if b["type"] == p) for p in pool_busy}
    bay_type = {b["id"]: b["type"] for b in bays}
    for bl in blocks:
        pool_busy[bay_type[bl.bay]].append((bl.start, bl.end))

    plan = {}
    for j in jobs:                                           # work already under way
        if j.fixed:
            s = j.fixed["start"]
            e = j.fixed.get("end", s + j.duration)
            tech_busy[j.fixed["tech"]].append((s, e))
            pool_busy[bay_type[j.fixed["bay"]]].append((s, e))

    def pool_free(p, s, e):
        return sum(1 for b0, b1 in pool_busy[p] if s < b1 and b0 < e) < capacity[p]

    todo = sorted((j for j in jobs if not j.fixed), key=order_key)
    for j in todo:
        pools = [p for p in sorted(pool_busy, key=lambda p: p != "express")   # express first if allowed
                 if p != "express" or (express_ok and express_ok(j))]
        best = None
        for t in techs:
            if j.skill not in t["skills"]:
                continue
            # Candidate starts: earliest possible, and whenever something frees up.
            ends = {e for _, e in tech_busy[t["id"]]} | {e for p in pools for _, e in pool_busy[p]}
            if t.get("lunch"):
                ends.add(t["lunch"][1])
            ends.add(t["shift"][0])
            earliest = max(now, j.release)
            for s in sorted({earliest} | {x for x in ends if x >= earliest}):
                e = elapsed(s, j.duration, t)
                if e is None or _overlaps(tech_busy[t["id"]], s, e):
                    continue
                pool = next((p for p in pools if pool_free(p, s, e)), None)
                if pool:                                     # earliest slot for this tech
                    rank = (e, len(t["skills"]))             # earliest finish; spare generalists
                    if best is None or rank < best[4]:
                        best = (s, e, t["id"], pool, rank)
                    break
        if best:
            s, e, tid, pool, _ = best
            tech_busy[tid].append((s, e))
            pool_busy[pool].append((s, e))
            plan[j.id] = {"start": s, "end": e, "tech": tid, "pool": pool}
    return plan
