"""The board as it stands at a given moment of the day.

Plan the morning once, then at time `now`:
  * jobs already finished drop off,
  * jobs already started are fixed where they are (bay, tech, start, end),
  * jobs not started yet keep their planned slot as a starting point (prev_*),
    so a re-plan only repairs what changed instead of starting over.
"""
from __future__ import annotations

import copy

from ..data.catalog import BAYS, TECHS
from .jobs import allocate
from .scheduler import solve


def morning_plan(day, time_limit: float = 2.0) -> tuple[list, list, dict, dict]:
    """(jobs, held, reserved, plan) for the day as planned at opening."""
    jobs, held, reserved = allocate(day, now=0)
    return jobs, held, reserved, solve(jobs, BAYS, TECHS, now=0, time_limit=time_limit)


def live_jobs(jobs: list, plan: dict, now: int) -> list:
    """Copy of the jobs as they stand at `now` (the originals are not touched)."""
    live = []
    for j in copy.deepcopy(jobs):
        a = plan["assignments"].get(j.id)
        if a and a["end"] <= now:                               # finished
            continue
        if a and (j.fixed or a["start"] < now):                 # under way: frozen
            j.fixed = {"bay": a["bay"], "tech": a["tech"], "start": a["start"], "end": a["end"]}
        elif a:                                                 # still to come
            j.prev_bay, j.prev_start, j.prev_tech = a["bay"], a["start"], a["tech"]
        live.append(j)
    return live
