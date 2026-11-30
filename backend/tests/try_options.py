"""Run the recovery pipeline for every stuck car in the demo and print the options.

Run from the backend folder:  python -m tests.try_options
"""
import time

from app.config import DEMO_DOW, DEMO_NOW, clock
from app.data.generator import build_demo_day
from app.engine.live import live_jobs, morning_plan
from app.engine.options import recover
from app.ml import eta_fn, get_models

day = build_demo_day()
eta, _ = get_models()                                   # honest P80 delivery times (Step 5)
jobs, held, reserved, morning = morning_plan(day)
live = live_jobs(jobs, morning, DEMO_NOW)
stuck = [("RO-1043", "BP-220")] + [(h["ro"], day.ros[h["ro"]].parts[0]) for h in held]

for rid, part in stuck:
    ro = day.ros[rid]
    t = time.perf_counter()
    r = recover(ro, part, day, DEMO_NOW, reserved, live, eta_days=eta_fn(eta, DEMO_DOW))
    print(f"\n=== {rid} {ro.customer} {ro.vehicle}: needs {part}, promised {clock(ro.promised)} "
          f"({r['generated']} options found, {r['evaluated']} re-planned, {time.perf_counter() - t:.1f}s)")
    for o in r["options"]:
        x = o.result
        mark = "*" if o is r["best"] else " "
        status = "ok" if x["ok"] else f"INVALID {[e['code'] for e in x['errors']]}"
        print(f" {mark} {o.title[:68]:<68} ready {x['ready_label']:<15} cost ${x['true_cost']:<5} "
              f"broken {x['broken_promises']} {x['knock_on_late'] or ''} consent={x['consent']} {status}")
