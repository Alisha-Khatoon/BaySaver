"""Will the parts be here when the customer arrives? (the "risky booking" check)

For each upcoming appointment:
  * known repair (e.g. "brake pads"): its parts are certain.
  * diagnosis booking (e.g. "brake noise"): the likely-parts model gives the odds
    of each possible repair.
For every part: on our shelf (and not already promised to someone) -> ready;
otherwise -> the ETA model's chance it arrives in time if we order TODAY.

    readiness = sum over possible repairs of  P(repair) x P(all its parts ready)

Below READINESS_RISK_THRESHOLD the booking is flagged, with what to do about it.
No separate "readiness classifier" is trained: it would learn the same thing
from the same data as the ETA model and the two could disagree. One model,
used two ways, stays consistent.
"""
from __future__ import annotations

from ..config import READINESS_RISK_THRESHOLD

TRANSFER_RELIABILITY = 0.97      # ASSUMPTION: an inter-store courier part makes a next-day booking
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
from ..data.catalog import JOBS, PARTS, STORES, SUPPLIERS
from .eta import EtaModel
from .likely_parts import LikelyParts


def _part_ready(part: str, days_ahead: int, booking_supplier: str, oem_only: bool,
                free: dict, eta: EtaModel, dow: int) -> dict:
    """Best realistic source, in order: our shelf, a sister store, a supplier order."""
    if free["MAIN"].get(part, 0) > 0:
        return {"part": part, "p": 1.0, "how": "on our shelf", "source": "MAIN"}
    for st in sorted(STORES[1:], key=lambda s: s["km"]):
        if days_ahead >= 1 and free[st["id"]].get(part, 0) > 0:
            return {"part": part, "p": TRANSFER_RELIABILITY, "source": st["id"],
                    "how": f"transfer from {st['name']} by courier"}
    sup = "OEM" if (oem_only or PARTS[part]["aftermarket"] is None) else booking_supplier
    p = eta.prob_within(sup, part, days_ahead, dow)
    return {"part": part, "p": p, "how": f"order today from {sup}: {round(p * 100)}% chance it lands in time",
            "supplier": sup, "source": "ORDER"}


def check_booking(bk: dict, eta: EtaModel, likely: LikelyParts, free: dict, dow: int = 0) -> dict:
    if bk["kind"] == "known":
        cands = [{"job": bk["job"], "name": JOBS[bk["job"]]["name"], "probability": 1.0,
                  "parts": JOBS[bk["job"]]["parts"], "action": "reserve"}]
    else:
        cands = likely.predict(bk["symptom"], bk["mileage"], bk["vehicle"].split()[0])
    readiness, detail = 0.0, []
    for c in cands:
        oem_only = JOBS[c["job"]]["safety"]
        parts = [_part_ready(p, bk["days_ahead"], bk["supplier"], oem_only, free, eta, dow) for p in c["parts"]]
        job_ready = 1.0
        for pr in parts:
            job_ready *= pr["p"]
        readiness += c["probability"] * job_ready
        detail.append({**c, "parts_ready": parts, "job_ready": round(job_ready, 3)})

    # Act now on the confident, cheap guesses: reserve shelf stock so nobody else takes it.
    actions = []
    for d in detail:
        if d["action"] == "reserve":
            for pr in d["parts_ready"]:
                if pr["source"] == "ORDER":
                    actions.append(f"Order {pr['part']} today ({pr['how']})")
                else:                                           # claim it so the next booking can't
                    free[pr["source"]][pr["part"]] -= 1
                    actions.append(f"Reserve {pr['part']}: {pr['how']}")
        elif d["action"] == "soft_hold":
            actions.append(f"Soft-hold: check stock for {d['name']} ({round(d['probability'] * 100)}% likely), "
                           f"don't buy yet")
    at_risk = readiness < READINESS_RISK_THRESHOLD
    if at_risk:
        actions += _fixes(bk, detail, eta, dow)
    return {"booking": bk["id"], "customer": bk["customer"], "vehicle": bk["vehicle"],
            "when": bk["day_label"], "kind": bk["kind"], "readiness": round(readiness, 3),
            "at_risk": at_risk, "candidates": detail, "actions": actions}


def _fixes(bk: dict, detail: list, eta: EtaModel, dow: int) -> list[str]:
    """For a risky booking: the best ways to make it safe."""
    main = max(detail, key=lambda d: d["probability"])
    if bk["kind"] == "diagnosis" and main["probability"] < 0.5:
        # Too uncertain to buy anything. Narrow the diagnosis instead of guessing.
        return ["Diagnosis too uncertain to pre-order (top cause "
                f"{round(main['probability'] * 100)}%): send a pre-visit questionnaire / remote code read",
                "Soft-hold the top causes' parts where in stock; order after diagnosis"]
    out = []
    for pr in main["parts_ready"]:
        if pr["p"] >= 0.95:
            continue
        best = max((s["id"] for s in SUPPLIERS
                    if s["kind"] == "OEM" or (not JOBS[main["job"]]["safety"] and PARTS[pr["part"]]["aftermarket"])),
                   key=lambda s: eta.prob_within(s, pr["part"], bk["days_ahead"], dow))
        p = eta.prob_within(best, pr["part"], bk["days_ahead"], dow)
        if best != pr.get("supplier"):
            out.append(f"Switch {pr['part']} to {best}: {round(p * 100)}% chance in time")
        safe_days = eta.honest_days(best, pr["part"], dow)
        if safe_days > bk["days_ahead"]:
            day = DAY_NAMES[(dow + int(-(-safe_days // 1))) % 7]
            out.append(f"Or offer to move the appointment to {day} or later (4 in 5 {best} orders arrive by then)")
    return out


def check_bookings(bookings: list, eta: EtaModel, likely: LikelyParts, inventory: dict,
                   reserved_today: dict, dow: int = 0, committed: list | None = None) -> list[dict]:
    """Earliest appointment first, so it gets first claim on stock.

    inventory       {store: {part: qty}}
    reserved_today  shelf parts promised to today's cars
    committed       [(store, part)] already taken by today's recovery decisions
    """
    free = {st: dict(parts) for st, parts in inventory.items()}
    for parts in reserved_today.values():
        for p in parts:
            free["MAIN"][p] = free["MAIN"].get(p, 0) - 1
    for st, p in committed or []:
        free[st][p] -= 1
    return [check_booking(bk, eta, likely, free, dow) for bk in sorted(bookings, key=lambda b: b["days_ahead"])]
