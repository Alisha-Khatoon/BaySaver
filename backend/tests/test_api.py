"""The API end to end, the way the dashboard uses it (offline, fast mode).

Run from the backend folder:  python -m pytest tests -q
"""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def api():
    with TestClient(app) as c:
        yield c


def wait(api, run_id, timeout=60, headers=None):
    since, steps = 0, []
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = api.get(f"/api/agent/run/{run_id}", params={"since": since}, headers=headers).json()
        steps += r["steps"]                              # the dashboard appends new steps like this
        since = r["next"]
        if r["done"]:
            return r, steps
        time.sleep(0.2)
    raise TimeoutError


def test_state_before_the_agent(api):
    s = api.post("/api/reset").json()
    assert s["now_label"] == "9:05 AM" and s["kpis"]["cars_stuck"] == 4
    assert {"ro", "bay", "tech", "start_label", "end_label", "status", "late"} <= set(s["board"][0])


def test_live_run_streams_steps_and_unsticks_every_car(api):
    api.post("/api/reset")
    run_id = api.post("/api/agent/run", json={"mode": "fast"}).json()["run_id"]
    final, steps = wait(api, run_id)
    assert final["error"] is None and final["result"]["driver"] == "rules"
    assert [s["kind"] for s in steps].count("tool") >= 8          # every step arrived, in order
    s = api.get("/api/state").json()
    assert s["kpis"]["cars_stuck"] == 0 and s["kpis"]["late_pickups"] == 0
    assert s["kpis"]["courier_runs"] == 1 and s["kpis"]["awaiting_customer"] == 2   # Grace and Sam
    k = s["kpis"]
    assert k["cars_on_board"] == 26 + k["walk_ins_fitted"]          # 25 + Kevin + walk-ins; finished stay visible
    assert k["walk_ins_fitted"] >= 1 and k["walk_in_revenue"] > 0   # backfill: idle gaps earn


def test_second_run_while_one_is_going_is_refused(api):
    api.post("/api/reset")
    first = api.post("/api/agent/run", json={"mode": "fast"}).json()["run_id"]
    assert api.post("/api/agent/run", json={"mode": "fast"}).status_code == 409
    wait(api, first)


def test_customer_says_yes_to_the_recall_plan(api):
    api.post("/api/reset")
    wait(api, api.post("/api/agent/run", json={"mode": "fast"}).json()["run_id"])
    r = api.post("/api/customer/RO-1038/reply", json={"choice": 1}).json()
    assert r["status"] == "applied"
    s = api.get("/api/state").json()
    grace = next(d for d in s["decisions"] if d["ro"] == "RO-1038")
    assert grace["consent"] == "customer_approved"
    assert api.post("/api/customer/RO-1038/reply", json={"choice": 1}).status_code == 409   # can't answer twice


def test_customer_wants_a_call(api):
    api.post("/api/reset")
    wait(api, api.post("/api/agent/run", json={"mode": "fast"}).json()["run_id"])
    assert api.post("/api/customer/RO-1038/reply", json={"choice": 2}).json()["status"] == "advisor_callback"


def test_bad_inputs_get_clear_errors(api):
    api.post("/api/reset")
    assert api.post("/api/customer/RO-1038/reply", json={"choice": 7}).status_code == 422
    assert api.post("/api/customer/RO-1038/reply", json={"choice": 1}).status_code == 409   # nothing asked yet
    assert api.get("/api/agent/run/nope").status_code == 404
    assert api.post("/api/agent/run", json={"mode": "turbo"}).status_code == 422


def test_what_if_options_bookings_and_model_report(api):
    api.post("/api/reset")
    o = api.get("/api/options/RO-1043").json()
    assert o["engine_pick"] and o["customer"] == "Sarah K."
    assert len(api.get("/api/bookings").json()["at_risk"]) >= 1
    m = api.get("/api/models").json()
    assert 0.75 <= m["eta"]["p80_coverage_trees"] <= 0.85


def test_advisor_approves_an_override(api):
    """The agent preferred a non-engine option: nothing moves until an advisor says yes."""
    from app.agent.tools import commit_option, find_options
    from app.main import _shops
    shop = _shops["default"]
    api.post("/api/reset")
    with shop.lock:
        found = find_options(shop.s, "RO-1043")
        other = next(o["id"] for o in found["options"] if o["id"] != found["engine_pick"])
        commit_option(shop.s, "RO-1043", other, "prefer a transfer over borrowing")
    assert api.get("/api/state").json()["kpis"]["awaiting_advisor"] == 1
    assert api.post("/api/advisor/RO-1043/decide", json={"approve": True}).json()["status"] == "applied"
    assert api.get("/api/state").json()["kpis"]["cars_stuck"] == 3          # Sarah's car is moving now


def test_sam_says_yes_and_his_car_is_booked_for_tomorrow(api):
    api.post("/api/reset")
    wait(api, api.post("/api/agent/run", json={"mode": "fast"}).json()["run_id"])
    assert api.post("/api/customer/RO-1046/reply", json={"choice": 1}).json()["status"] == "applied"
    s = api.get("/api/state").json()
    assert s["kpis"]["awaiting_customer"] == 1 and s["kpis"]["cars_stuck"] == 0



def test_one_tap_approval_mode(api):
    """The deck's promise: the agent proposes, an advisor approves each fix with one tap."""
    from app.agent.state import Session
    from app.main import _shops
    shop = _shops["default"]
    with shop.lock:
        shop.s = Session.demo(approval="every_change")
        shop.runs = {}
    wait(api, api.post("/api/agent/run", json={"mode": "fast"}).json()["run_id"])
    s = api.get("/api/state").json()
    assert s["kpis"]["proposed"] == 4 and s["kpis"]["decisions_applied"] == 0   # nothing changed yet
    before = s["board"]
    results = api.post("/api/advisor/approve-all").json()["results"]
    assert sorted(r["status"] for r in results) == ["applied", "applied", "awaiting_customer", "awaiting_customer"]
    after = api.get("/api/state").json()
    assert after["kpis"]["cars_stuck"] == 0 and after["kpis"]["late_pickups"] == 0
    assert after["board"] != before
    log = api.get("/api/audit").json()
    actors = {e["actor"] for e in log}
    assert {"system", "agent", "advisor"} <= actors
    assert not any("555" in str(e) for e in log)                    # no phone numbers in the audit trail
    api.post("/api/reset")


def test_each_visitor_has_a_private_demo_day(api):
    """Two people clicking at once must never see each other's runs."""
    a, b = {"X-Visitor": "visitor-aaa"}, {"X-Visitor": "visitor-bbb"}
    api.post("/api/reset", headers=a)
    api.post("/api/reset", headers=b)
    wait(api, api.post("/api/agent/run", json={"mode": "fast"}, headers=a).json()["run_id"], headers=a)
    assert api.get("/api/state", headers=a).json()["decisions"]           # A ran the agent
    assert not api.get("/api/state", headers=b).json()["decisions"]       # B's day is untouched


def test_ai_repeating_a_commit_makes_no_duplicate_proposal(api):
    """The live AI once proposed Sarah twice: 4 cars showed as 7 proposals and Approve all failed."""
    from app.agent.tools import commit_option, find_options
    from app.main import _shops
    shop = _shops["default"]
    api.post("/api/reset")
    with shop.lock:
        shop.s.approval = "every_change"
        pick = find_options(shop.s, "RO-1043")["engine_pick"]
        assert commit_option(shop.s, "RO-1043", pick, "")["status"] == "proposed"
        assert "already has a decision" in commit_option(shop.s, "RO-1043", pick, "")["error"]
    assert api.get("/api/state").json()["kpis"]["proposed"] == 1
    assert api.post("/api/advisor/approve-all").json()["results"][0]["status"] == "applied"


def test_customers_texted_still_counts_after_they_reply(api):
    """The counter used to fall back to 0 once customers answered."""
    api.post("/api/reset")
    wait(api, api.post("/api/agent/run", json={"mode": "fast"}).json()["run_id"])
    api.post("/api/customer/RO-1046/reply", json={"choice": 1})
    k = api.get("/api/state").json()["kpis"]
    assert k["awaiting_customer"] == 1 and k["customers_texted"] >= 2


def test_guard_rail_test_blocks_every_staged_mistake(api):
    """The 'Test the guard rails' button: 6 staged AI mistakes, each stopped by the real code."""
    api.post("/api/reset")
    r, steps = wait(api, api.post("/api/agent/run", json={"mode": "test"}).json()["run_id"])
    errors = [st["result"]["error"] for st in steps if st["kind"] == "tool" and "error" in st["result"]]
    assert len(errors) == 4                                   # no look, no reason, made-up option, duplicate
    assert any(st["kind"] == "guard" and st["blocked"] for st in steps)       # made-up time and price
    assert any(st["kind"] == "check" for st in steps) and any(st["kind"] == "takeover" for st in steps)
    assert api.get("/api/state").json()["kpis"]["cars_stuck"] == 0           # the playbook finished the day
