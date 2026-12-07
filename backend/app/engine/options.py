"""Recovery options for a repair order whose part isn't available, and the
cost model that ranks them.

For one stuck car we:
  1. list every real way to get the part (generate_options),
  2. drop options that are worse in every way than another (prune_dominated),
  3. re-plan the WHOLE day with each remaining option (scheduler, warm-started),
  4. run each plan through the validator and the consent policy,
  5. price it with TRUE cost, including knock-on lateness for OTHER customers,
  6. pick: keep every promise first, then lowest true cost (choose).

True cost = dealer spend (courier, rush) + loaner days + idle bay time
            + PROMISE_BREAK_WEIGHT for every customer whose promise breaks
            + DELAY_COST_PER_HOUR for every business hour they wait past it.
Parts quality is never traded silently: an aftermarket part is only offered
for customer-pay, non-safety jobs, and always needs the customer's consent.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

from ..config import (BORROW_SAFETY_MARGIN_MIN, COURIER_BASE, DELAY_COST_PER_HOUR, COURIER_PER_KM, COURIER_RUNS, DAY_MINUTES, LABOR_RATE_PER_HOUR,
                      LOANER_PER_DAY, MOVE_OUT_MINUTES, PROMISE_BREAK_WEIGHT, RUSH_FEE, clock)
from ..data.catalog import BAYS, PARTS, STORES, SUPPLIERS, TECHS, part_category, quoted_days
from .consent import consent_tier, Change
from .scheduler import Block, Job, solve
from .validator import validate

DAY = 24 * 60                    # minutes in a calendar day (our clock counts from 7:00 AM)
DELIVERY_AT = 60                 # supplier deliveries land 8:00 AM on their day
SHORT_WAIT = 30                  # waiting less than this: leave the car on the lift
OPTION_TIME_LIMIT = 0.5          # solver time per option (it starts from the live plan)
SOFT_ERRORS = {"CONSENT_REQUIRED"}   # not a broken plan: just needs the customer's yes


# --- When does a part really arrive? -------------------------------------------
def courier_run(now: int) -> int:
    """The next inter-store courier run we can still make (picking takes 15 min)."""
    for run in COURIER_RUNS:
        if run >= now + 15:
            return run
    return DAY + COURIER_RUNS[0]                                # first run tomorrow


def courier_arrival(now: int, km: float) -> int:
    """Next courier run plus driving time."""
    return courier_run(now) + 20 + round(1.2 * km)


def courier_cost(store: dict, run: int, booked_runs: set | None) -> int:
    """A run that's already going to that store carries extra parts for free."""
    if booked_runs and (store["id"], run) in booked_runs:
        return 0
    return round(COURIER_BASE + COURIER_PER_KM * store["km"])


def stand_in_eta_days(supplier: dict, part: str) -> float:
    """Placeholder until Step 5's ML model: quoted days x how late this supplier
    usually runs. Step 5 replaces this with an 80th-percentile prediction."""
    return supplier["promise_days"] * supplier["true_ratio"]


def delivery_minute(days: float) -> int:
    return max(1, math.ceil(days)) * DAY + DELIVERY_AT


# --- 1. Every real way to get the part -----------------------------------------
@dataclass
class Option:
    kind: str                       # ALT_SHELF | BORROW | TRANSFER | RUSH | ORDER | BACKORDER
    title: str
    for_part: str                   # what the job needs
    part: str                       # what gets fitted (may be an OEM-approved superseded number)
    grade: str                      # oem | oem_alt | aftermarket
    arrival: int                    # minute the part is in our parts room
    spend: float                    # what the DEALER pays (courier, rush fee)
    customer_delta: float = 0       # change to the customer's bill (- = cheaper)
    borrow_from: str | None = None  # BORROW: whose reserved part we take
    backfill_arrival: int | None = None
    courier: tuple | None = None    # (store id, run minute) when a courier run is used
    note: str = ""
    id: str = ""                    # short handle the agent uses to pick an option
    result: dict = field(default_factory=dict)


def generate_options(ro, part: str, day, now: int, reserved: dict, live: list,
                     eta_days=stand_in_eta_days, booked_runs: set | None = None) -> list[Option]:
    opts: list[Option] = []
    inv = day.inventory
    candidates = [part] + PARTS[part]["alternates"]             # same part, or superseded OEM number
    grade_of = lambda p: "oem" if p == part else "oem_alt"
    reserved_here = sum(r.count(part) for r in reserved.values())

    # a) A superseded OEM part already on our shelf (and not promised to anyone).
    for alt in PARTS[part]["alternates"]:
        if inv["MAIN"].get(alt, 0) > 0:
            opts.append(Option("ALT_SHELF", f"Fit superseded OEM part {alt} from our shelf", part, alt,
                               "oem_alt", now + 5, 0))
    if inv["MAIN"].get(part, 0) > reserved_here:
        opts.append(Option("ALT_SHELF", f"Use a free {part} from our shelf", part, part, "oem", now + 5, 0))

    # b) Borrow a part reserved for a car that hasn't started yet, and courier a
    #    replacement in before that car needs it. Nobody waits if the timing works.
    not_started = {j.id: j for j in live if not j.fixed}
    sisters = [s for s in STORES if s["id"] != "MAIN"]
    nearest = sorted(((s["km"], s, p) for s in sisters for p in candidates if inv[s["id"]].get(p, 0) > 0),
                     key=lambda x: x[0])
    for other, parts in reserved.items():
        if other == ro.id or part not in parts or other not in not_started or not nearest:
            continue
        km, store, p = nearest[0]
        back, run = courier_arrival(now, km), courier_run(now)
        lender = not_started[other]
        latest_safe_start = lender.promised - lender.duration          # last moment it can start
        if back + BORROW_SAFETY_MARGIN_MIN > latest_safe_start:
            continue                                                    # too risky for the lender
        opts.append(Option("BORROW", f"Borrow the {part} reserved for {other}; courier its replacement "
                           f"from {store['name']}", part, part, "oem", now + 5,
                           courier_cost(store, run, booked_runs), borrow_from=other,
                           backfill_arrival=back, courier=(store["id"], run),
                           note=f"{other} can't start before {clock(back)}; "
                                f"{latest_safe_start - back} min of slack if the courier is late"))

    # c) Transfer from a sister store on the next courier run.
    for km, store, p in nearest:
        run = courier_run(now)
        shared = " (joins a run already booked)" if booked_runs and (store["id"], run) in booked_runs else ""
        opts.append(Option("TRANSFER", f"Transfer {p} from {store['name']} by courier{shared}", part, p,
                           grade_of(p), courier_arrival(now, km), courier_cost(store, run, booked_runs),
                           courier=(store["id"], run)))

    # d) Order from a supplier. A national backorder overrides any quote.
    po = next((o for o in day.open_orders if o["ro"] == ro.id and o["part"] == part), None)
    if po and po["status"] == "backordered":
        opts.append(Option("BACKORDER", f"Wait for the OEM backorder ({po['note']})", part, part, "oem",
                           po["eta"], 0))
    else:
        for sup in SUPPLIERS:
            aftermarket = sup["kind"] == "AFTERMARKET"
            if aftermarket and (ro.oem_only or PARTS[part]["aftermarket"] is None):
                continue                                          # warranty / safety: OEM only
            days = eta_days(sup, part)
            delta = (PARTS[part]["aftermarket"] - PARTS[part]["price"]) if aftermarket else 0
            quoted = quoted_days(sup, part_category(part))
            opts.append(Option("ORDER", f"Order from {sup['name']} (quoted {quoted}d, honest {days:.1f}d)", part, part, "aftermarket" if aftermarket else "oem",
                               delivery_minute(days), 0, customer_delta=delta))
        opts.append(Option("RUSH", "Rush OEM order, next morning", part, part, "oem",
                           DAY + DELIVERY_AT, RUSH_FEE))
    for i, o in enumerate(opts, 1):
        o.id = f"{ro.id}:{i}"
    return opts


# --- 2. Drop options that are worse in every way -------------------------------
def prune_dominated(opts: list[Option]) -> list[Option]:
    """Option A dominates B if it arrives no later, costs no more, is the same or a
    better grade, and doesn't borrow. Keeps the number of re-plans small at scale."""
    rank = {"oem": 0, "oem_alt": 0, "aftermarket": 1}
    keep = []
    for b in opts:
        dominated = any(a is not b and a.borrow_from is None and b.borrow_from is None
                        and a.arrival <= b.arrival and a.spend <= b.spend
                        and rank[a.grade] <= rank[b.grade] and a.customer_delta <= b.customer_delta
                        and (a.arrival, a.spend, a.title) < (b.arrival, b.spend, b.title)
                        for a in opts)
        if not dominated:
            keep.append(b)
    return keep


# --- 3-5. Re-plan the day with an option, check it, price it -------------------
def evaluate(opt: Option, ro, live: list, now: int, baseline_late: set[str]) -> dict:
    jobs = copy.deepcopy(live)
    target = next((j for j in jobs if j.id == ro.id), None)
    on_lift = target.fixed["bay"] if target and target.fixed else None
    if target is None:                                          # a held-back car: add it now
        target = Job(ro.id, ro.minutes, ro.skill, max(now, ro.arrival), ro.promised, True, ro.revenue)
        jobs.append(target)
    target.fixed = None
    target.release = max(now, ro.arrival, opt.arrival)
    if on_lift:
        target.prev_bay = on_lift

    blocks, idle = [], 0
    if on_lift and opt.arrival - now > SHORT_WAIT:              # long wait: roll the car off the lift
        blocks.append(Block(on_lift, now, now + MOVE_OUT_MINUTES, f"move {ro.id} out"))
        idle = MOVE_OUT_MINUTES
    elif on_lift:                                               # short wait: keep it on the lift
        idle = max(0, opt.arrival - now)
    if opt.borrow_from:
        victim = next(j for j in jobs if j.id == opt.borrow_from)
        victim.release = max(victim.release, opt.backfill_arrival)

    today = target.release + ro.minutes <= DAY_MINUTES
    if not today:                                               # can't be done today: off the board
        jobs.remove(target)
    plan = solve(jobs, BAYS, TECHS, now=now, blocks=blocks, time_limit=OPTION_TIME_LIMIT)

    if today and ro.id in plan["assignments"]:
        ready = plan["assignments"][ro.id]["end"]
    elif today:
        # The part lands in time, but no qualified tech has room left today (the
        # solver proved it). Honest answer: first job tomorrow morning.
        ready = (target.release // DAY + 1) * DAY + ro.minutes
    else:                                                       # part itself lands on a later day
        ready = _next_day_finish(target.release, ro.minutes)

    # Validator: an independent check of the new plan (consent judged separately below).
    parts_plan = {ro.id: [{"for_part": opt.for_part, "part": opt.part, "grade": opt.grade,
                           "ready_at": opt.arrival, "customer_delta": opt.customer_delta}]}
    if opt.borrow_from:
        parts_plan[opt.borrow_from] = [{"for_part": opt.for_part, "part": opt.for_part, "grade": "oem",
                                        "ready_at": opt.backfill_arrival}]
    check_ros = {ro.id: ro}
    report = validate(plan, jobs, BAYS, TECHS, now=now, blocks=blocks, ros=check_ros, parts_plan=parts_plan)
    hard = [e for e in report["errors"] if e["code"] not in SOFT_ERRORS]

    # Who ends up late? Count every broken promise the option CAUSES, not just this car's.
    late_now = {jid for jid, a in plan["assignments"].items()
                if a["end"] > next(j.promised for j in jobs if j.id == jid)}
    knock_on = sorted(late_now - baseline_late - {ro.id})
    target_late = ready > ro.promised
    broken = int(target_late) + len(knock_on)
    # How LATE, not just whether: business hours past each broken promise (this car + knock-on).
    promised = {j.id: j.promised for j in jobs}
    late_hours = business_hours_late(ready, ro.promised) + sum(
        business_hours_late(plan["assignments"][k]["end"], promised[k]) for k in knock_on)
    delay_cost = round(late_hours * DELAY_COST_PER_HOUR)

    days_out = ready // DAY                                     # nights the customer is without the car
    loaner_days = days_out if (ro.needs_loaner or ro.safety) else 0
    loaner = loaner_days * LOANER_PER_DAY
    idle_cost = round(idle / 60 * LABOR_RATE_PER_HOUR)
    tier, why = consent_tier(Change(ro.id, ready if ready <= DAY_MINUTES else None, ro.promised,
                                    opt.customer_delta, opt.grade == "aftermarket"))
    return {"ok": not hard, "errors": hard, "ready": ready, "ready_label": clock(ready),
            "promise_kept": not target_late, "knock_on_late": knock_on, "broken_promises": broken,
            "spend": opt.spend, "loaner_days": loaner_days, "loaner": loaner,
            "idle_minutes": idle, "idle_cost": idle_cost, "promise_cost": broken * PROMISE_BREAK_WEIGHT,
            "late_hours": round(late_hours, 1), "delay_cost": delay_cost,
            "true_cost": round(opt.spend + loaner + idle_cost + broken * PROMISE_BREAK_WEIGHT + delay_cost),
            "customer_delta": opt.customer_delta, "consent": tier, "consent_reason": why,
            "solver_ms": plan["ms"], "plan": plan, "jobs": jobs, "blocks": [b.__dict__ for b in blocks]}


def business_hours_late(ready: int, promised: int) -> float:
    """Hours past the promise, counting only shop hours (11 per day), so a car late
    by 'tomorrow morning' isn't charged for the night."""
    if ready <= promised:
        return 0.0
    days, rem = divmod(ready - promised, DAY)
    return days * DAY_MINUTES / 60 + min(rem, DAY_MINUTES) / 60


def _next_day_finish(release: int, minutes: int) -> int:
    """Finish time when the work happens on the part's arrival day (or the day after
    if it lands too late to finish). Assumes a tech is free that morning."""
    d, t = divmod(release, DAY)
    if t + minutes > DAY_MINUTES:
        d, t = d + 1, DELIVERY_AT
    return d * DAY + t + minutes


# --- 6. The decision rule ------------------------------------------------------
def choose(opts: list[Option]) -> Option | None:
    """Promise first, then lowest true cost. Ties: ready sooner."""
    valid = [o for o in opts if o.result.get("ok")]
    if not valid:
        return None
    return min(valid, key=lambda o: (o.result["broken_promises"], o.result["true_cost"], o.result["ready"]))


def recover(ro, part: str, day, now: int, reserved: dict, live: list, eta_days=stand_in_eta_days,
            booked_runs: set | None = None, keep=None) -> dict:
    """The whole pipeline for one stuck car. Returns ranked options and the pick.
    keep: optional filter, to re-price just one option (an approval) instead of all of them."""
    baseline = solve(live, BAYS, TECHS, now=now, time_limit=OPTION_TIME_LIMIT)
    baseline_late = {jid for jid, a in baseline["assignments"].items()
                     if a["end"] > next(j.promised for j in live if j.id == jid)}
    all_opts = generate_options(ro, part, day, now, reserved, live, eta_days, booked_runs)
    opts = [o for o in all_opts if keep(o)] if keep else prune_dominated(all_opts)
    for o in opts:
        o.result = evaluate(o, ro, live, now, baseline_late)
    best = choose(opts)
    opts.sort(key=lambda o: (not o.result["ok"], o.result["broken_promises"], o.result["true_cost"],
                             o.result["ready"]))
    return {"ro": ro.id, "part": part, "generated": len(all_opts), "evaluated": len(opts),
            "options": opts, "best": best}
