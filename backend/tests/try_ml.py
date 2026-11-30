"""Print how well each model does on data it never saw, and today's booking check.

Run from the backend folder:  python -m tests.try_ml
"""
from app.data.generator import build_demo_day
from app.engine.jobs import allocate
from app.ml import get_models
from app.ml.readiness import check_bookings

eta, likely = get_models()
print("HONEST ETA (held-out orders)")
for k, v in eta.report.items():
    print(f"  {k:<24} {v}")
print("  ->", "XGBoost trees" if eta.use_trees else "lookup table", "used")
for s in ("OEM", "QS", "APD"):
    print("  ", eta.explain(s, "BP-220"))

print("\nLIKELY PARTS (held-out diagnosis ROs)")
for k, v in likely.report.items():
    print(f"  {k:<34} {v}")
print("  -> make split", "kept" if likely.use_make else "dropped (no gain)")

print("\nUPCOMING BOOKINGS")
day = build_demo_day()
_, _, reserved = allocate(day)
for c in check_bookings(day.bookings, eta, likely, day.inventory, reserved, committed=[("STORE_B", "BP-220")]):
    flag = "AT RISK" if c["at_risk"] else "ok"
    print(f"  {c['booking']} {c['when']:<12} {c['vehicle']:<16} {c['kind']:<9} ready {c['readiness']:.0%} {flag}")
    for a in c["actions"]:
        print(f"      - {a}")
