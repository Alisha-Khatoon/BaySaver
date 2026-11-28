"""Plan the demo day's opening schedule and print it as a text board.

Run from the backend folder:  python -m tests.try_scheduler
"""
from app.config import clock
from app.data.catalog import BAYS, TECHS
from app.data.generator import build_demo_day
from app.engine.scheduler import Job, solve

day = build_demo_day()
# Parts already on a truck can't be fitted before they arrive.
in_transit = {po["ro"]: po["eta"] for po in day.open_orders if po["status"] == "in_transit"}

jobs = []
for ro in day.ros.values():
    if ro.walk_in:                      # walk-ins haven't arrived when the day is planned
        continue
    release = max(ro.arrival, in_transit.get(ro.id, 0))
    jobs.append(Job(ro.id, ro.minutes, ro.skill, release, ro.promised, True, ro.revenue,
                    fixed=day.pinned.get(ro.id)))

plan = solve(jobs, BAYS, TECHS, now=0, time_limit=1.0)
print(f"status={plan['status']}  solved in {plan['ms']} ms  unscheduled={plan['unscheduled']}\n")

names = {t["id"]: t["name"] for t in TECHS}
for bay in BAYS:
    row = sorted((a["start"], rid, a) for rid, a in plan["assignments"].items() if a["bay"] == bay["id"])
    cells = [f"{rid} {clock(a['start'])}-{clock(a['end'])} ({names[a['tech']]})" for _, rid, a in row]
    print(f"{bay['id']:>3} [{bay['type']:<7}] " + " | ".join(cells))

late = [(rid, clock(a["end"]), clock(day.ros[rid].promised)) for rid, a in plan["assignments"].items()
        if a["end"] > day.ros[rid].promised]
print(f"\nlate pickups: {late or 'none'}")
