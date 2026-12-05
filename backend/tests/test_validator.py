"""Break a valid plan on purpose, one rule at a time, and prove the validator
catches each break (and raises no false alarm on the clean plan).

Run from the backend folder:  python -m pytest tests -q
"""
import copy

import pytest

from app.data.catalog import BAYS, TECHS
from app.data.generator import build_demo_day
from app.engine.consent import ASK, AUTO, AUTO_NOTIFY, Change, consent_tier
from app.engine.jobs import jobs_from_day
from app.engine.scheduler import Block, Job, solve
from app.engine.validator import validate

DAY = build_demo_day()
JOBS, HELD = jobs_from_day(DAY)
ROS = {j.id: DAY.ros[j.id] for j in JOBS}
STOCK = DAY.inventory["MAIN"]
PLAN = solve(JOBS, BAYS, TECHS, now=0, time_limit=1.0)


def check(plan, jobs=JOBS, **kw):
    ros = {j.id: DAY.ros[j.id] for j in jobs}
    return validate(plan, jobs, BAYS, TECHS, now=0, ros=ros, stock=STOCK, open_orders=DAY.open_orders, **kw)


def codes(report):
    return {i["code"] for i in report["errors"]}


def free_job(pred=lambda j: True):
    """A scheduled, not-in-progress job matching pred."""
    return next(j for j in JOBS if not j.fixed and j.id in PLAN["assignments"] and pred(j))


def test_clean_plan_passes():
    r = check(PLAN)
    assert r["ok"], r["errors"]


def test_parts_problems_are_held_back():
    """The three parts disruptions never reach the board: they go to the agent instead."""
    held = {h["ro"]: h["reasons"][0] for h in HELD}
    assert set(held) == {"RO-1038", "RO-1039", "RO-1046"}
    assert "backordered" in held["RO-1038"] and "wrong part" in held["RO-1039"]
    assert "never ordered" in held["RO-1046"]                     # the silent stall


def test_scheduling_a_car_without_its_part_is_caught():
    """If someone ignores stock and schedules the backordered airbag job anyway."""
    ro = DAY.ros["RO-1038"]
    naive = JOBS + [Job(ro.id, ro.minutes, ro.skill, ro.arrival, ro.promised, True, ro.revenue)]
    plan = solve(naive, BAYS, TECHS, now=0, time_limit=1.0)
    assert "PART_UNAVAILABLE" in codes(check(plan, jobs=naive))


def test_tech_double_booked():
    p = copy.deepcopy(PLAN)
    a, b = [x for x in JOBS if not x.fixed and x.skill == "maintenance"][:2]
    p["assignments"][b.id].update(tech=p["assignments"][a.id]["tech"], start=p["assignments"][a.id]["start"],
                                  end=p["assignments"][a.id]["start"] + b.duration)
    assert "TECH_OVERLAP" in codes(check(p))


def test_bay_double_booked():
    p = copy.deepcopy(PLAN)
    ids = [j.id for j in JOBS if not j.fixed][:2]
    p["assignments"][ids[1]]["bay"] = p["assignments"][ids[0]]["bay"]
    p["assignments"][ids[1]]["start"] = p["assignments"][ids[0]]["start"]
    assert "BAY_OVERLAP" in codes(check(p))


def test_blocked_bay():
    a = PLAN["assignments"][free_job().id]
    block = Block(a["bay"], a["start"], a["start"] + 10, "moving stalled car")
    assert "BAY_OVERLAP" in codes(check(PLAN, blocks=[block]))


def test_wrong_skill():
    p = copy.deepcopy(PLAN)
    j = free_job(lambda j: j.skill == "engine")
    p["assignments"][j.id]["tech"] = "T10"                  # Sofia: maintenance only
    assert "WRONG_SKILL" in codes(check(p))


def test_part_not_arrived():
    p = copy.deepcopy(PLAN)
    p["assignments"]["RO-1034"]["start"] = 60               # its converter lands at 10:30
    assert "TOO_EARLY" in codes(check(p))


def test_in_progress_job_moved():
    p = copy.deepcopy(PLAN)
    p["assignments"]["RO-1043"]["bay"] = "B1"               # Sarah's car is already on B3
    assert "MOVED_IN_PROGRESS" in codes(check(p))


def test_express_bay_misuse():
    p = copy.deepcopy(PLAN)
    p["assignments"][free_job(lambda j: j.skill == "engine").id]["bay"] = "B9"
    assert "EXPRESS_MISUSE" in codes(check(p))


def test_lunch_pause_missing():
    p = copy.deepcopy(PLAN)
    paused = next(k for k, a in p["assignments"].items() if a.get("lunch_pause"))
    p["assignments"][paused]["end"] -= 30                   # pretend the tech skipped lunch
    assert "WRONG_DURATION" in codes(check(p))


def test_job_lost():
    p = copy.deepcopy(PLAN)
    del p["assignments"][free_job().id]
    assert "JOB_LOST" in codes(check(p))


def test_aftermarket_on_safety_job_blocked():
    pp = {"RO-1043": [{"for_part": "BP-220", "part": "BP-220", "grade": "aftermarket", "ready_at": 0}]}
    assert "OEM_REQUIRED" in codes(check(PLAN, parts_plan=pp))


def test_superseded_oem_part_is_fine_for_safety_job():
    pp = {"RO-1043": [{"for_part": "BP-220", "part": "BP-220S", "grade": "oem_alt", "ready_at": 0}]}
    assert "OEM_REQUIRED" not in codes(check(PLAN, parts_plan=pp))


def test_price_increase_needs_consent_until_approved():
    j = free_job(lambda j: not ROS[j.id].oem_only and ROS[j.id].parts)
    part = ROS[j.id].parts[0]
    pp = {j.id: [{"for_part": part, "part": part, "grade": "oem", "ready_at": 0, "customer_delta": 40}]}
    assert "CONSENT_REQUIRED" in codes(check(PLAN, parts_plan=pp))
    assert "CONSENT_REQUIRED" not in codes(check(PLAN, parts_plan=pp, consents={j.id: True}))


def test_consent_tiers():
    assert consent_tier(Change("x", 500, 500))[0] == AUTO
    assert consent_tier(Change("x", 520, 500))[0] == AUTO_NOTIFY      # 20 min late
    assert consent_tier(Change("x", 545, 500))[0] == ASK              # 45 min late
    assert consent_tier(Change("x", 400, 500, customer_price_delta=25))[0] == ASK
    assert consent_tier(Change("x", 400, 500, part_substitution=True))[0] == ASK
    assert consent_tier(Change("x", None, 500))[0] == ASK             # not today


@pytest.mark.parametrize("policy", ["promise_first", "balanced"])
def test_scheduler_output_always_validates(policy):
    """The scheduler and the validator agree, whichever policy the dealer picks."""
    plan = solve(JOBS, BAYS, TECHS, now=0, time_limit=1.0, policy=policy)
    assert check(plan)["ok"], check(plan)["errors"]


def test_bay_numbering_respects_a_car_pinned_later_in_the_day():
    """Regression: a car pinned to B3 from 9:05 must not block B3 for the whole morning."""
    from app.engine.scheduler import _number_bays
    lifts = [{"id": "L1", "type": "lift"}, {"id": "L2", "type": "lift"}]
    a = {"pinned": {"bay": "L1", "tech": "T1", "start": 125, "end": 200, "fixed": True},
         "early1": {"pool": "lift", "start": 0, "end": 100},
         "early2": {"pool": "lift", "start": 10, "end": 110}}
    _number_bays(a, lifts, [], {})
    assert {a["early1"]["bay"], a["early2"]["bay"]} == {"L1", "L2"}     # L1 is free before 9:05
