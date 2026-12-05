"""The agent: does the right thing, can't break the rules, survives LLM failure.

A scripted fake LLM stands in for the real one, so these run offline.
Run from the backend folder:  python -m pytest tests -q
"""
import json

import pytest

from app.agent import agent, llm, messages
from app.agent.state import Session
from app.data.catalog import BAYS, TECHS
from app.engine.validator import validate


@pytest.fixture(autouse=True)
def no_real_llm():
    llm._override = None
    yield
    llm._override = None


def fake(script):
    """A fake model: returns the scripted tool calls in order, then plain text.
    A None in the script simulates the API failing at that point."""
    it = iter(script)

    def model(messages_, tools):
        if not tools:                                    # SMS rewrites: say nothing -> template
            return None
        step = next(it, "done")
        if step is None:
            return None
        if step == "done":
            return {"role": "assistant", "content": "All handled."}
        name, args = step
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"c{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    return model


@pytest.fixture(scope="module")
def ruled():
    s = Session.demo()
    return s, agent.run_rules(s)


def decision(s, ro):
    return next(d for d in s.decisions if d.ro == ro)


# --- the playbook on the demo morning --------------------------------------------
def test_every_stuck_car_gets_a_decision(ruled):
    s, out = ruled
    assert {d.ro for d in s.decisions} == {"RO-1043", "RO-1038", "RO-1039", "RO-1046"}
    assert s.stuck() == []


def test_sarah_borrows_and_the_recall_car_waits_for_the_customer(ruled):
    s, _ = ruled
    assert decision(s, "RO-1043").status == "applied" and "Borrow" in decision(s, "RO-1043").option["title"]
    grace = decision(s, "RO-1038")
    assert grace.status == "awaiting_customer" and "Reply 1" in grace.message["text"]


def test_transfers_share_one_courier_run(ruled):
    s, _ = ruled
    assert len(s.booked_runs) == 1                       # one van to Store B carries the parts
    assert decision(s, "RO-1039").option["true_cost_usd"] == 0


def test_sam_is_told_now_that_his_car_will_be_ready_tomorrow(ruled):
    """The 4-hour job can't fit after the part lands, so Sam is asked at 9:05, not surprised at 4 PM."""
    s, _ = ruled
    sam = decision(s, "RO-1046")
    assert sam.status == "awaiting_customer" and "tomorrow" in sam.message["text"]


def test_stock_moves_exactly_once(ruled):
    s, _ = ruled
    b = s.day.inventory["STORE_B"]
    assert (b["BP-220"], b["OS-710B"], b["TS-760"]) == (1, 0, 1)   # Sam's part waits for his yes
    assert "BP-220" in s.reserved["RO-1043"] and "BP-220" not in s.reserved.get("RO-1058", [])


def test_final_board_passes_the_validator(ruled):
    s, _ = ruled
    report = validate(s.plan, s.jobs, BAYS, TECHS, now=s.now)
    assert report["ok"], report["errors"]


# --- limits the LLM can't get around -----------------------------------------------
def test_llm_cannot_commit_an_invented_option():
    s = Session.demo()
    llm._override = fake([("find_options", {"ro": "RO-1043"}),
                          ("commit_option", {"ro": "RO-1043", "option_id": "RO-1043:99", "reason": "x"}),
                          ("finish", {"summary": "done"})])
    out = agent.run_llm(s)
    errors = [st["result"].get("error") for st in out["steps"] if st["kind"] == "tool"]
    assert any("isn't one of the options" in (e or "") for e in errors)
    assert s.decisions == []


def test_llm_override_goes_to_an_advisor_and_changes_nothing():
    s = Session.demo()
    board_before = json.dumps(s.plan, sort_keys=True, default=str)
    found = agent.FUNCS["find_options"](s, "RO-1043")
    other = next(o["id"] for o in found["options"] if o["id"] != found["engine_pick"] and o["valid"])
    llm._override = fake([("commit_option", {"ro": "RO-1043", "option_id": other, "reason": "I prefer it"}),
                          ("finish", {"summary": "done"})])
    agent.run_llm(s)
    assert decision(s, "RO-1043").status == "awaiting_advisor"
    assert json.dumps(s.plan, sort_keys=True, default=str) == board_before


def test_step_limit_stops_a_looping_llm():
    s = Session.demo()
    llm._override = fake([("list_stuck_cars", {})] * 100)
    out = agent.run_llm(s)
    assert out["steps"][-1]["kind"] == "stopped"


def test_llm_failure_mid_run_is_taken_over_by_the_playbook():
    s = Session.demo()
    pick = agent.FUNCS["find_options"](s, "RO-1043")["engine_pick"]
    llm._override = fake([("commit_option", {"ro": "RO-1043", "option_id": pick, "reason": "engine pick"}),
                          None])                         # API dies after the first decision
    out = agent.run(s)
    assert out["driver"] == "llm+rules"
    assert any(st["kind"] == "takeover" for st in out["steps"])          # one notebook, both drivers
    assert len(s.decisions) == 4 and [d.ro for d in s.decisions].count("RO-1043") == 1


# --- the SMS fact guard ---------------------------------------------------------------
FACTS = {"customer": "Sarah K.", "vehicle": "Honda Civic", "ready": "10:25 AM", "promised": "5:00 PM",
         "dealer": "Riverside Auto Service"}


def test_llm_sms_with_a_made_up_time_is_replaced_by_the_template():
    llm._override = lambda m, t: {"role": "assistant", "content": "Hi Sarah! Your Civic is ready at 9:30 AM."}
    assert messages.compose("early", FACTS)["by"] == "template"


def test_llm_sms_with_correct_facts_is_used():
    llm._override = lambda m, t: {"role": "assistant",
                                  "content": "Hi Sarah, great news: your Civic will be ready by 10:25 AM!"}
    assert messages.compose("early", FACTS)["by"] == "llm"


def test_made_up_price_is_caught():
    assert not messages.facts_ok("It'll cost $40 extra.", FACTS)


def test_options_go_stale_after_another_decision():
    """Options priced before another car was decided can't be committed."""
    s = Session.demo()
    early = agent.FUNCS["find_options"](s, "RO-1039")["engine_pick"]
    sarah = agent.FUNCS["find_options"](s, "RO-1043")["engine_pick"]
    agent.FUNCS["commit_option"](s, "RO-1043", sarah, "engine pick")
    out = agent.FUNCS["commit_option"](s, "RO-1039", early, "engine pick")
    assert "out of date" in out["error"]


def test_old_tool_results_are_trimmed_to_save_tokens():
    msgs = [{"role": "system", "content": "x"}] + [{"role": "tool", "content": "y" * 1000}] * 4
    sent = agent._compact(msgs)
    assert [len(m["content"]) for m in sent[1:]] == [173, 173, 1000, 1000]


def test_a_plain_text_answer_ends_the_run_cleanly():
    s = Session.demo()
    s.disruption.clear(); s.held = []                      # nothing stuck: finishing is legitimate
    llm._override = fake([("list_stuck_cars", {})])      # then answers in plain text, no finish() call
    out = agent.run_llm(s)
    assert out["steps"][-1]["kind"] == "finish" and out["agent_notes"] == "All handled."


def test_an_override_without_a_reason_is_refused():
    s = Session.demo()
    found = agent.FUNCS["find_options"](s, "RO-1043")
    other = next(o["id"] for o in found["options"] if o["id"] != found["engine_pick"])
    assert "needs a reason" in agent.FUNCS["commit_option"](s, "RO-1043", other, "")["error"]


def test_finishing_early_gets_a_nudge_then_the_playbook_finishes_the_job():
    """The LLM says it's done with cars still stuck: it's told, and leftovers never get dropped."""
    s = Session.demo()
    llm._override = fake([("finish", {"summary": "All cars handled."}),
                          ("finish", {"summary": "Really, all handled."})])
    out = agent.run(s)
    kinds = [st["kind"] for st in out["steps"]]
    assert "check" in kinds and "takeover" in kinds
    assert s.stuck() == [] and len(s.decisions) == 4
    assert "All cars" not in out["summary"]                # the record comes from code, not the LLM
