"""Quick self-check of the scheduler's plan against the hard rules.
(Step 3's validator will do this properly; this is a sanity check.)
Run:  python -m tests.check_rules
"""
from app.data.catalog import BAYS, TECHS
from app.data.generator import build_demo_day
from app.engine.scheduler import Job, solve

day = build_demo_day()
in_transit = {po["ro"]: po["eta"] for po in day.open_orders if po["status"] == "in_transit"}
jobs = [Job(r.id, r.minutes, r.skill, max(r.arrival, in_transit.get(r.id, 0)), r.promised, True, r.revenue,
            fixed=day.pinned.get(r.id)) for r in day.ros.values() if not r.walk_in]
plan = solve(jobs, BAYS, TECHS, now=0)
A, tech = plan["assignments"], {t["id"]: t for t in TECHS}
problems = []
for rid, a in A.items():
    t = tech[a["tech"]]
    ls, le = t["lunch"]
    if a["start"] < t["shift"][0] or a["end"] > t["shift"][1]:
        problems.append(f"{rid} outside {t['name']}'s shift")
    if ls <= a["start"] < le:
        problems.append(f"{rid} starts during {t['name']}'s lunch")
    if a.get("lunch_pause") and not (a["start"] < ls and a["end"] > le):
        problems.append(f"{rid} marked as pausing but doesn't span lunch")
for key in ("bay", "tech"):
    for r1, a in A.items():
        for r2, b in A.items():
            if r1 < r2 and a[key] == b[key] and a["start"] < b["end"] and b["start"] < a["end"]:
                problems.append(f"{r1} and {r2} double-book {key} {a[key]}")
paused = [f"{rid} ({tech[a['tech']]['name']})" for rid, a in A.items() if a.get("lunch_pause")]
print("problems:", problems or "none")
print("jobs that pause for lunch:", paused or "none")
