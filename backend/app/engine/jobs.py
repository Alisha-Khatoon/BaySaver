"""Turn today's repair orders into scheduler Jobs, using what the parts room really has.

A job can only go on the board once its parts exist: on the shelf, or on a truck
that lands before the job starts (that sets the job's release time). Anything else
is held back with a plain reason. This is where the "silent stall" gets caught:
a car whose part isn't in stock and was never ordered.
"""
from __future__ import annotations

from .scheduler import Job


def jobs_from_day(day, now: int = 0, include_walk_ins: bool = False) -> tuple[list[Job], list[dict]]:
    """Return (jobs ready to schedule, held-back repair orders with the reason)."""
    jobs, held, _ = allocate(day, now, include_walk_ins)
    return jobs, held


def allocate(day, now: int = 0, include_walk_ins: bool = False):
    """Same as jobs_from_day, plus which shelf parts are reserved for which car:
    {ro: [part, ...]}. Options use this to "borrow" a part reserved for a later job."""
    stock = dict(day.inventory["MAIN"])                         # copy: we reserve as we go
    reserved: dict[str, list[str]] = {}
    pos = {(po["ro"], po["part"]): po for po in day.open_orders}
    jobs, held = [], []
    # In-progress work first (it already has its parts or is the live problem),
    # then by promise time, so the most urgent customer gets the last part on the shelf.
    order = sorted(day.ros.values(), key=lambda r: (r.id not in day.pinned, r.promised))
    for ro in order:
        if ro.walk_in and not include_walk_ins:
            continue
        if ro.id in day.pinned:                                 # under way: stays where it is
            jobs.append(Job(ro.id, ro.minutes, ro.skill, ro.arrival, ro.promised, True, ro.revenue,
                            fixed=day.pinned[ro.id]))
            continue
        release, reasons = max(now, ro.arrival), []
        for part in ro.parts:
            po = pos.get((ro.id, part))
            if po and po["status"] == "in_transit":
                release = max(release, po["eta"])               # can't start before it lands
            elif stock.get(part, 0) > 0:
                stock[part] -= 1                                # reserve it for this car
                reserved.setdefault(ro.id, []).append(part)
            elif po and po["status"] == "backordered":
                reasons.append(f"{part} backordered ({po['note']})")
            elif po and po["status"] == "received_wrong":
                reasons.append(f"{part}: wrong part received ({po['received_part']})")
            else:
                reasons.append(f"{part} not in stock and never ordered")
        if reasons:
            held.append({"ro": ro.id, "reasons": reasons, "safety": ro.safety})
        else:
            jobs.append(Job(ro.id, ro.minutes, ro.skill, release, ro.promised, not ro.walk_in,
                            ro.revenue))
    return jobs, held, reserved
