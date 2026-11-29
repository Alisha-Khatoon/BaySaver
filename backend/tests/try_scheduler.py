"""Plan the demo day's opening schedule and print it as a text board.

Run from the backend folder:  python -m tests.try_scheduler
"""
from app.config import clock
from app.data.catalog import BAYS, TECHS
from app.data.generator import build_demo_day
from app.engine.jobs import jobs_from_day
from app.engine.scheduler import solve
from app.engine.validator import validate

day = build_demo_day()
# Only cars whose parts exist go on the board; the rest are held with a reason.
jobs, held = jobs_from_day(day)
for h in held:
    print(f"held back: {h['ro']}: {'; '.join(h['reasons'])}")

plan = solve(jobs, BAYS, TECHS, now=0, time_limit=1.0)
report = validate(plan, jobs, BAYS, TECHS, now=0, ros={j.id: day.ros[j.id] for j in jobs},
                  stock=day.inventory["MAIN"], open_orders=day.open_orders)
print(f"validator: ok={report['ok']} errors={len(report['errors'])} warnings={len(report['warnings'])}")
print(f"status={plan['status']}  solved in {plan['ms']} ms  unscheduled={plan['unscheduled']}\n")

names = {t["id"]: t["name"] for t in TECHS}
for bay in BAYS:
    row = sorted((a["start"], rid, a) for rid, a in plan["assignments"].items() if a["bay"] == bay["id"])
    cells = [f"{rid} {clock(a['start'])}-{clock(a['end'])} ({names[a['tech']]})" for _, rid, a in row]
    print(f"{bay['id']:>3} [{bay['type']:<7}] " + " | ".join(cells))

late = [(rid, clock(a["end"]), clock(day.ros[rid].promised)) for rid, a in plan["assignments"].items()
        if a["end"] > day.ros[rid].promised]
print(f"\nlate pickups: {late or 'none'}")
