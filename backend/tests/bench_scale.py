"""How does the scheduler cope with bigger dealerships?

Clones the demo dealership k times (k x bays, k x techs, k x repair orders),
times a full morning plan, then a live 2-second re-plan after a part delay.
Run from the backend folder:  python -m tests.bench_scale
"""
from app.data.catalog import BAYS, TECHS
from app.data.generator import build_demo_day
from app.engine.scheduler import Job, solve

day = build_demo_day()
in_transit = {po["ro"]: po["eta"] for po in day.open_orders if po["status"] == "in_transit"}
base = [ro for ro in day.ros.values() if not ro.walk_in]


def build(k):
    bays = [dict(b, id=f"{b['id']}_{c}") for c in range(k) for b in BAYS]
    techs = [dict(t, id=f"{t['id']}_{c}") for c in range(k) for t in TECHS]
    jobs = []
    for c in range(k):
        for ro in base:
            fixed = day.pinned.get(ro.id)
            if fixed:
                fixed = dict(fixed, bay=f"{fixed['bay']}_{c}", tech=f"{fixed['tech']}_{c}")
            jobs.append(Job(f"{ro.id}_{c}", ro.minutes, ro.skill, max(ro.arrival, in_transit.get(ro.id, 0)),
                            ro.promised, True, ro.revenue, fixed=fixed))
    return bays, techs, jobs


def row(label, budget, k, bays, techs, jobs, plan):
    print(f"{label:<14} {budget:>5}s {k:>4}x {len(bays):>5} {len(techs):>6} {len(jobs):>5} "
          f"{plan['status']:>9} {plan['ms']:>7} {plan['total_late_min']:>9} {len(plan['unscheduled']):>8}")


print(f"{'mode':<14} {'budget':>6} {'size':>5} {'bays':>5} {'techs':>6} {'jobs':>5} "
      f"{'status':>9} {'ms':>7} {'late min':>9} {'unsched':>8}")
for budget, k in [(2, 1), (2, 2), (2, 4), (10, 4), (10, 6)]:
    bays, techs, jobs = build(k)
    row("full plan", budget, k, bays, techs, jobs, solve(jobs, bays, techs, now=0, time_limit=budget))

# Live re-plan: take the 6x morning plan; at 10:00 AM one job's part is 90 min late.
# Re-plan with only 2 s, starting from the live plan instead of from scratch.
bays, techs, jobs = build(6)
morning = solve(jobs, bays, techs, now=0, time_limit=10)
NOW = 180
live = []
for j in jobs:
    a = morning["assignments"].get(j.id)
    if a and not a.get("fixed"):
        if a["start"] < NOW:                                    # already started -> fixed in place
            j.fixed = {"bay": a["bay"], "tech": a["tech"], "start": a["start"], "end": a["end"]}
        else:
            j.prev_bay, j.prev_start, j.prev_tech = a["bay"], a["start"], a["tech"]
    if j.fixed and j.fixed.get("end", j.fixed["start"] + j.duration) <= NOW:        # already finished -> drop
        continue
    live.append(j)
victim = next(j for j in live if not j.fixed)
victim.release = max(victim.release, NOW) + 90
row("re-plan 10AM", 2, 6, bays, techs, live, solve(live, bays, techs, now=NOW, time_limit=2))
