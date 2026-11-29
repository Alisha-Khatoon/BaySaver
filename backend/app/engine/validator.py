"""Independent safety check: nothing reaches a person until it passes here.

The solver already tries to obey these rules, so why check again?
  * Models have bugs (building Step 2 we found three: lunch, bay numbering,
    in-progress jobs). A second, simpler implementation catches them.
  * Plans don't only come from the solver: advisors drag jobs by hand, and the
    AI agent proposes options. "The agent proposes, the validator disposes."

It is written differently from the solver on purpose (plain Python, sorted
sweeps instead of CP-SAT constraints) so the same bug is unlikely to be in both.
It never fixes anything itself: it reports what is wrong, and the caller re-plans.

Each problem has a stable code (e.g. TECH_OVERLAP) so the UI, the agent and the
tests can react to it, plus a plain-English message for people.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass

from ..config import DAY_MINUTES, EXPRESS_MAX_MINUTES
from ..data.catalog import LUNCH_MINUTES, PARTS
from .consent import ASK, AUTO_NOTIFY, Change, consent_tier

ERROR, WARNING = "error", "warning"


@dataclass
class Issue:
    code: str
    severity: str          # error = plan can't be applied | warning = allowed, but flag it
    ro: str | None
    message: str


def validate(plan: dict, jobs: list, bays: list[dict], techs: list[dict], now: int,
             blocks: list | None = None, ros: dict | None = None,
             parts_plan: dict | None = None, consents: dict | None = None,
             stock: dict | None = None, open_orders: list | None = None) -> dict:
    """Check a plan against every hard rule.

    plan        output of scheduler.solve() (or a hand-edited copy of it)
    jobs        the scheduler Jobs the plan was made for
    ros         RepairOrders by id: enables the parts, OEM, safety and consent checks
    parts_plan  {ro: [{"for_part", "part", "grade", "ready_at", "customer_delta"}]}
                  for_part: what the job needs (BP-220); part: what is fitted (BP-220 or
                  superseded BP-220S); grade: "oem" | "oem_alt" | "aftermarket"
    consents    {ro: True} once the customer has approved a change (SMS reply, call)
    stock       parts on the shelf {part: qty}; with open_orders, lets the validator check on
                its own that every scheduled car really has its parts
    """
    issues: list[Issue] = []
    add = lambda code, ro, msg, sev=ERROR: issues.append(Issue(code, sev, ro, msg))
    A = plan.get("assignments", {})
    job = {j.id: j for j in jobs}
    bay = {b["id"]: b for b in bays}
    tech = {t["id"]: t for t in techs}
    blocks = blocks or []
    ros = ros or {}
    parts_plan = parts_plan or {}
    consents = consents or {}

    # 1) Every job is accounted for exactly once: scheduled or openly unscheduled.
    unscheduled = set(plan.get("unscheduled", []))
    for jid in A:
        if jid not in job:
            add("UNKNOWN_JOB", jid, f"{jid} is in the plan but isn't a real job")
    for jid in unscheduled & set(A):
        add("DOUBLE_LISTED", jid, f"{jid} is both scheduled and unscheduled")
    for jid, j in job.items():
        if jid not in A and jid not in unscheduled:
            add("JOB_LOST", jid, f"{jid} vanished from the plan")
        elif jid in unscheduled and j.mandatory:
            add("NOT_SCHEDULED", jid, f"{jid} doesn't fit today", WARNING)

    # 2) Per-job rules.
    for jid, a in A.items():
        j = job.get(jid)
        if j is None:
            continue
        b, t = bay.get(a.get("bay")), tech.get(a.get("tech"))
        s, e = a["start"], a["end"]
        if b is None:
            add("BAD_BAY", jid, f"{jid} is in bay {a.get('bay')}, which doesn't exist")
        if t is None:
            add("BAD_TECH", jid, f"{jid} is given to {a.get('tech')}, who doesn't exist")
        if j.fixed:                                    # work under way can't be moved
            fe = j.fixed.get("end", j.fixed["start"] + j.duration)
            if (a.get("bay"), a.get("tech"), s, e) != (j.fixed["bay"], j.fixed["tech"], j.fixed["start"], fe):
                add("MOVED_IN_PROGRESS", jid, f"{jid} is already being worked on and was moved")
            continue
        if s < max(now, j.release):
            add("TOO_EARLY", jid, f"{jid} starts {s - max(now, j.release)} min before its car/part is ready")
        if e > DAY_MINUTES:
            add("AFTER_CLOSE", jid, f"{jid} runs past closing")
        if b and b["type"] == "express" and not (j.skill == "maintenance" and j.duration <= EXPRESS_MAX_MINUTES):
            add("EXPRESS_MISUSE", jid, f"{jid} isn't short maintenance but is in express bay {b['id']}")
        if t is None:
            continue
        if j.skill not in t["skills"]:
            add("WRONG_SKILL", jid, f"{t['name']} isn't qualified for {j.skill} work ({jid})")
        if s < t["shift"][0] or e > t["shift"][1]:
            add("OFF_SHIFT", jid, f"{jid} falls outside {t['name']}'s shift")
        # Elapsed time must be work time, plus exactly one lunch pause if it spans lunch.
        expected = j.duration
        if t.get("lunch"):
            ls, le = t["lunch"]
            if ls <= s < le:
                add("STARTS_IN_LUNCH", jid, f"{jid} starts during {t['name']}'s lunch")
            if s < ls < s + j.duration:
                expected += LUNCH_MINUTES
        if e - s != expected:
            add("WRONG_DURATION", jid, f"{jid} takes {e - s} min on the board but needs {expected}")

    # 3) Shared resources: sort by start and compare neighbours (O(n log n), fine at any size).
    by_bay, by_tech = defaultdict(list), defaultdict(list)
    for bl in blocks:
        by_bay[bl.bay].append((bl.start, bl.end, f"[{bl.label}]"))
    for jid, a in A.items():
        if a.get("bay") in bay:
            by_bay[a["bay"]].append((a["start"], a["end"], jid))
        if a.get("tech") in tech:
            by_tech[a["tech"]].append((a["start"], a["end"], jid))
    for code, groups, what in (("BAY_OVERLAP", by_bay, "bay"), ("TECH_OVERLAP", by_tech, "tech")):
        for rid, items in groups.items():
            items.sort()
            for (s1, e1, x1), (s2, e2, x2) in zip(items, items[1:]):
                if s2 < e1:
                    add(code, x2 if not x2.startswith("[") else x1,
                        f"{x1} and {x2} overlap in {what} {rid} for {e1 - s2} min")

    # 4) Business rules that need the repair-order details.
    for jid, a in A.items():
        ro, j = ros.get(jid), job.get(jid)
        if ro is None or j is None:
            continue
        lines = parts_plan.get(jid, [])
        planned = {ln["for_part"] for ln in lines}
        for p in ro.parts:                              # every part the job needs has a plan
            if lines and p not in planned:
                add("PART_MISSING", jid, f"{jid} needs {p} but no source is planned")
        for ln in lines:
            if not j.fixed and a["start"] < ln["ready_at"]:
                add("PART_NOT_READY", jid, f"{jid} starts before {ln['part']} arrives")
            if ln["grade"] == "aftermarket":
                base = PARTS.get(ln["for_part"], {})
                if ro.oem_only:
                    why = "warranty" if ro.pay == "warranty" else "safety-critical"
                    add("OEM_REQUIRED", jid, f"{jid} is {why}: aftermarket {ln['part']} isn't allowed")
                elif base.get("aftermarket") is None:
                    add("NO_AFTERMARKET", jid, f"{ln['part']} has no approved aftermarket version")

    # 4b) Independent stock check: hand out shelf stock in start order; a part on a
    #     truck only counts if it lands before the job starts. Backorders and wrong
    #     deliveries don't count.
    if stock is not None:
        shelf = dict(stock)
        po = {(o["ro"], o["part"]): o for o in (open_orders or [])}
        for st, jid in sorted((a["start"], k) for k, a in A.items()):
            ro, j = ros.get(jid), job.get(jid)
            if ro is None or j is None or j.fixed:      # in-progress shortages are the live problem
                continue
            covered = {ln["for_part"] for ln in parts_plan.get(jid, [])}
            for part in ro.parts:
                o = po.get((jid, part))
                if part in covered or (o and o["status"] == "in_transit" and o["eta"] <= st):
                    continue
                if shelf.get(part, 0) > 0:
                    shelf[part] -= 1
                else:
                    add("PART_UNAVAILABLE", jid, f"{jid} is scheduled but {part} isn't on the shelf "
                        f"or on a truck that lands in time")

    # 5) Consent: compare the plan to what each customer agreed to.
    consent_needed = []
    for jid, ro in ros.items():
        if jid not in job or ro.walk_in:
            continue
        a = A.get(jid)
        lines = parts_plan.get(jid, [])
        sub = any(ln["grade"] == "aftermarket" for ln in lines)
        delta = 0 if ro.pay == "warranty" else sum(ln.get("customer_delta", 0) for ln in lines)
        tier, why = consent_tier(Change(jid, a["end"] if a else None, ro.promised, delta, sub))
        if tier == ASK:
            consent_needed.append({"ro": jid, "tier": tier, "reason": why, "approved": bool(consents.get(jid))})
            if not consents.get(jid):
                add("CONSENT_REQUIRED", jid, f"{jid}: customer must approve first ({why})")
        elif tier == AUTO_NOTIFY:
            consent_needed.append({"ro": jid, "tier": tier, "reason": why, "approved": True})
            add("NOTIFY_CUSTOMER", jid, f"{jid}: text the customer the new time ({why})", WARNING)
        # A safety repair that isn't done means the car must not go home.
        if ro.safety and a is None:
            add("SAFETY_HOLD", jid, f"{jid} has an open safety repair: don't release the car; offer a loaner",
                WARNING)

    errors = [asdict(i) for i in issues if i.severity == ERROR]
    warnings = [asdict(i) for i in issues if i.severity == WARNING]
    return {"ok": not errors, "errors": errors, "warnings": warnings, "consent": consent_needed}
