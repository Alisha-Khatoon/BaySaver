"""Recovery options: the right ones are offered, the rules hold, the pick is sensible.

Run from the backend folder:  python -m pytest tests -q
"""
import copy

import pytest

from app.config import DEMO_NOW
from app.data.generator import build_demo_day
from app.engine import options as O
from app.engine.live import live_jobs, morning_plan

DAY = build_demo_day()
JOBS, HELD, RESERVED, MORNING = morning_plan(DAY)
LIVE = live_jobs(JOBS, MORNING, DEMO_NOW)


@pytest.fixture(scope="module")
def sarah():
    return O.recover(DAY.ros["RO-1043"], "BP-220", DAY, DEMO_NOW, RESERVED, LIVE)


def test_sarah_borrows_ellas_pads_and_nobody_is_late(sarah):
    best = sarah["best"]
    assert best.kind == "BORROW" and best.borrow_from == "RO-1058"
    assert best.result["ok"] and best.result["broken_promises"] == 0
    assert best.result["consent"] == "auto"                 # same price, part and promise


def test_every_option_was_checked_by_the_validator(sarah):
    for o in sarah["options"]:
        assert "ok" in o.result and "consent" in o.result


def test_borrow_not_offered_when_lender_has_no_slack():
    tight = copy.deepcopy(LIVE)
    ella = next(j for j in tight if j.id == "RO-1058")
    ella.promised = 300                                     # Ella now needs her car by noon
    opts = O.generate_options(DAY.ros["RO-1043"], "BP-220", DAY, DEMO_NOW, RESERVED, tight)
    assert not any(o.kind == "BORROW" for o in opts)


def test_safety_and_warranty_jobs_never_get_aftermarket():
    for rid, part in [("RO-1043", "BP-220"), ("RO-1038", "AB-900")]:
        opts = O.generate_options(DAY.ros[rid], part, DAY, DEMO_NOW, RESERVED, LIVE)
        assert all(o.grade != "aftermarket" for o in opts)


def test_customer_pay_job_can_be_offered_aftermarket_but_must_ask():
    r = O.recover(DAY.ros["RO-1039"], "OS-710", DAY, DEMO_NOW, RESERVED, LIVE)
    am = [o for o in r["options"] if o.grade == "aftermarket"]
    assert am and all(o.result["consent"] == "ask" for o in am)


def test_backordered_recall_part_waits_and_keeps_the_car_with_a_loaner():
    r = O.recover(DAY.ros["RO-1038"], "AB-900", DAY, DEMO_NOW, RESERVED, LIVE)
    assert [o.kind for o in r["options"]] == ["BACKORDER"]
    assert r["best"].result["loaner_days"] >= 20            # safety: car can't go home


def test_dominated_options_are_pruned():
    a = O.Option("TRANSFER", "fast cheap", "P", "P", "oem", 100, 10)
    b = O.Option("RUSH", "slow pricey", "P", "P", "oem", 500, 60)
    c = O.Option("ORDER", "aftermarket, cheaper for customer", "P", "P", "aftermarket", 900, 0,
                 customer_delta=-40)
    assert O.prune_dominated([a, b, c]) == [a, c]           # b loses on every count; c is cheaper for the customer


def test_courier_times():
    assert O.courier_arrival(125, 18) == 240 + 20 + 22      # 11:00 run + travel
    assert O.courier_arrival(400, 18) == 420 + 42           # 1:40 PM: 15 min to pick, makes the 2 PM run
    assert O.courier_arrival(410, 18) > O.DAY               # 1:50 PM: misses it -> tomorrow's first run


def test_a_job_that_cant_fit_today_is_never_given_a_fake_same_day_time():
    """Regression: Sam's 4-hour job can't start before 11:42 and no engine tech has
    4 free hours after that, so 'ready today' would be a made-up time."""
    from app.agent.state import Session
    from app.agent.tools import find_options
    s = Session.demo()
    for rid in ("RO-1043", "RO-1039"):
        f = find_options(s, rid)
        s.apply(rid, s.last_options[rid][f["engine_pick"]])
    f = find_options(s, "RO-1046")
    for o in s.last_options["RO-1046"].values():
        if hasattr(o, "result") and o.result["ok"]:
            on_board = "RO-1046" in o.result["plan"]["assignments"]
            assert on_board or o.result["ready"] >= O.DAY       # scheduled today, or honestly tomorrow+


def test_two_hours_late_beats_two_weeks_late():
    """Regression (found by the simulation): lateness is priced by how long, not just yes/no."""
    assert O.business_hours_late(500, 400) < O.business_hours_late(400 + 14 * O.DAY, 400)
    assert O.business_hours_late(300, 400) == 0
