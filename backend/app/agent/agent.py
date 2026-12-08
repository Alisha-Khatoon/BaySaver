"""The disruption agent: investigates, decides within the rules, and explains.

Who does what (bounded autonomy):
  LLM        chooses WHAT TO LOOK AT and in what order (which car first, which
             part to check), then explains the outcome in plain words.
  Engine     makes every decision: solver plans, validator checks, the fixed
             rule (promises first, then lowest true cost) picks.
  Tools      the only way to act; they enforce the limits (see tools.py).
  Person     approves overrides; customers approve anything the consent policy
             says needs them.

Two drivers use exactly the same tools, so behaviour and limits are identical:
  run_llm()   a plain tool-calling loop (~40 lines, no framework), capped at
              AGENT_MAX_STEPS tool calls.
  run_rules() a fixed playbook used when no LLM is configured or it fails
              mid-run. The demo works offline, every time.
Every step goes into a trace the dashboard shows ("the agent's notebook").
"""
from __future__ import annotations

import json
import time

from ..config import AGENT_MAX_STEPS, clock
from . import llm
from .state import Session
from .tools import FUNCS, SCHEMAS

SYSTEM = """You are the parts-disruption assistant for a car dealership service department.
It is {now}. Goal: get every stuck car moving again while keeping customer promises.
How to work:
- Start with list_stuck_cars. Handle cars already on a lift first (they block a bay),
  then safety jobs, then the earliest promise.
- For each car call find_options, then commit_option with the engine_pick unless you
  have a strong reason not to (any other choice goes to a human advisor). A commit may
  come back "proposed": that's normal, the advisor approves it with one tap. Move on.
- Decide cars ONE AT A TIME: each commit changes stock and the board, so always call
  find_options again for the next car rather than reusing old results.
- Give every commit_option a one-sentence reason.
- Afterwards call check_upcoming_bookings, then finish with a summary of at most two
  sentences. Scheduled repairs are NOT completed yet; say "scheduled", not "done".
Never invent times, prices, names or parts; only use what the tools return."""


class Trace:
    def __init__(self):
        self.steps, self.t0 = [], time.perf_counter()

    def add(self, kind: str, **data) -> None:
        self.steps.append({"t_ms": round((time.perf_counter() - self.t0) * 1000), "kind": kind, **data})


def _call(s: Session, trace: Trace, name: str, args: dict) -> dict:
    fn = FUNCS.get(name)
    if fn is None:
        out = {"error": f"unknown tool {name}"}
    else:
        try:
            out = fn(s, **args)
        except TypeError as e:                                 # wrong/missing arguments
            out = {"error": f"bad arguments for {name}: {e}"}
    trace.add("tool", tool=name, args=args, result=out)
    return out


# --- driver 1: the LLM chooses the investigation path -----------------------------------
def run_llm(s: Session, trace: "Trace | None" = None) -> dict | None:
    """Returns the result, or None if the LLM failed (trace keeps what it did so far).

    The LLM's word that it's "done" is checked, not trusted: if any car is still
    stuck, it's told which ones and must carry on (once). run() then hands any
    leftovers to the playbook, so no car is ever silently dropped.
    """
    trace = trace or Trace()
    msgs = [{"role": "system", "content": SYSTEM.format(now=clock(s.now))},
            {"role": "user", "content": "New disruption reported. Please handle today's stuck cars."}]
    nudged = False
    for _ in range(AGENT_MAX_STEPS):
        reply = llm.chat(_compact(msgs), SCHEMAS)
        if reply is None:                                      # LLM down: caller falls back to rules
            trace.add("llm_failed", why=llm.last_error)
            return None
        msgs.append({k: v for k, v in reply.items() if k in ("role", "content", "tool_calls")})
        calls = reply.get("tool_calls") or []
        finishing = not calls or any(c["function"]["name"] == "finish" for c in calls)
        if finishing:
            notes = reply.get("content") or ""
            for c in calls:
                if c["function"]["name"] == "finish":
                    try:
                        notes = json.loads(c["function"].get("arguments") or "{}").get("summary", notes)
                    except ValueError:
                        pass
            left = [c["ro"] for c in s.stuck()]
            if left and not nudged:                            # claims done, but it isn't
                nudged = True
                note = f"Not finished: these cars are still stuck: {', '.join(left)}. Handle them first."
                trace.add("check", why=note)
                for c in calls:                                # every tool call needs an answer
                    msgs.append({"role": "tool", "tool_call_id": c["id"], "content": note})
                if not calls:
                    msgs.append({"role": "user", "content": note})
                continue
            trace.add("finish", summary=notes)
            return _result(s, trace, "llm", summarize(s), notes)
        if reply.get("content"):
            trace.add("thought", text=reply["content"])
        for c in calls:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            out = _call(s, trace, name, args)
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(out, default=str)})
    trace.add("stopped", why=f"step limit ({AGENT_MAX_STEPS}) reached")
    return _result(s, trace, "llm", summarize(s))


def _compact(msgs: list[dict], keep: int = 2) -> list[dict]:
    """Short memory: only the latest `keep` tool results go in full; older ones are
    trimmed (those cars are already decided). Keeps every call well under the
    free tier's tokens-per-minute limit instead of growing with each step."""
    tool_idx = [i for i, m in enumerate(msgs) if m["role"] == "tool"]
    old = set(tool_idx[:-keep])
    return [dict(m, content=m["content"][:160] + " ...(trimmed)") if i in old and len(m["content"]) > 160
            else m for i, m in enumerate(msgs)]


# --- driver 2: the fixed playbook ----------------------------------------------------
def run_rules(s: Session, trace: "Trace | None" = None) -> dict:
    trace = trace or Trace()
    while True:
        stuck = _call(s, trace, "list_stuck_cars", {})["stuck"]
        stuck = [c for c in stuck if c["ro"] not in {d.ro for d in s.decisions}]
        if not stuck:
            break
        car = sorted(stuck, key=lambda c: (not c["on_lift"], not c["safety"], s.day.ros[c["ro"]].promised))[0]
        _call(s, trace, "check_part", {"part": car["part"]})
        found = _call(s, trace, "find_options", {"ro": car["ro"]})
        if not found.get("engine_pick"):
            trace.add("escalate", ro=car["ro"], why="no valid option: advisor must decide")
            s.held = [h for h in s.held if h["ro"] != car["ro"]]
            s.disruption.pop(car["ro"], None)
            continue
        _call(s, trace, "commit_option", {"ro": car["ro"], "option_id": found["engine_pick"],
                                          "reason": "engine pick: keeps promises at the lowest true cost"})
    _call(s, trace, "check_upcoming_bookings", {})
    return _result(s, trace, "rules", summarize(s))


# --- driver 3: a staged, badly behaved AI (the "Test the guard rails" button) ----------------
def run_guard_test(s: Session, trace: "Trace | None" = None) -> dict:
    """A scripted AI that makes the mistakes real LLMs make. The script is fake on purpose;
    every block is the REAL code path the live agent goes through (same tools, same checks),
    so this shows what happens when the AI gets it wrong. The playbook finishes the day."""
    from .messages import facts_ok
    trace = trace or Trace()
    say = lambda text: trace.add("thought", text=text, staged=True)

    say("Staged test: this 'AI' makes typical mistakes on purpose. Each block you see is the real safety code.")
    stuck = _call(s, trace, "list_stuck_cars", {})["stuck"]
    if not stuck:
        return _result(s, trace, "guard-test", summarize(s))
    car = stuck[0]["ro"]

    say("Mistake 1: decide a fix without looking at the options first.")
    _call(s, trace, "commit_option", {"ro": car, "option_id": "A", "reason": "looks fine"})

    found = _call(s, trace, "find_options", {"ro": car})
    pick = found.get("engine_pick")
    other = next((o["id"] for o in found.get("options", []) if o["id"] != pick), None)
    if other:
        say("Mistake 2: ignore the engine's pick and give no reason.")
        _call(s, trace, "commit_option", {"ro": car, "option_id": other, "reason": ""})

    say("Mistake 3: invent an option that doesn't exist.")
    _call(s, trace, "commit_option", {"ro": car, "option_id": "Z", "reason": "the fastest one"})

    if pick:
        _call(s, trace, "commit_option", {"ro": car, "option_id": pick, "reason": ""})   # correct this time
        say("Mistake 4: decide the same car a second time.")
        _call(s, trace, "commit_option", {"ro": car, "option_id": pick, "reason": ""})

    say("Mistake 5: write the customer a message with a made-up time and price.")
    rob = s.day.ros[car]
    ready = next((o["ready"] for o in found.get("options", []) if o["id"] == pick), "")
    bad = f"Hi {rob.customer.split()[0]}! Your {rob.vehicle} will be ready at 9:30 AM and today's repair is $0."
    ok = facts_ok(bad, {"customer": rob.customer, "vehicle": rob.vehicle, "ready": ready})
    trace.add("guard", test="message facts", text=bad, ready=ready, blocked=not ok,
              why="9:30 AM and $0 aren't in the plan" if not ok else "")

    say("Mistake 6: say 'all done' while cars are still stuck.")
    left = [c["ro"] for c in s.stuck()]
    if left:
        trace.add("check", why=f"Not finished: these cars are still stuck: {', '.join(left)}. Handle them first.")
        trace.add("takeover", why="staged AI quit early; rule-based playbook continues from the current state")
    out = run_rules(s, trace)
    out.update(driver="guard-test", fallback_reason="staged test")
    return out


def run(s: Session, mode: str = "auto", trace: "Trace | None" = None) -> dict:
    """mode "auto": the LLM when configured, otherwise (or if it fails) the playbook.
    mode "fast": the playbook straight away (demo backup, ~2 s).
    One notebook throughout: if the LLM fails mid-run, its steps stay and the
    playbook carries on from the same state. Pass a Trace to watch it live."""
    trace = trace or Trace()
    if mode == "test":
        return run_guard_test(s, trace)
    if mode == "fast":
        out = run_rules(s, trace)
        out["fallback_reason"] = "fast mode chosen"
        return out
    if not llm.available():
        out = run_rules(s, trace)
        out["fallback_reason"] = "no LLM configured"
        return out
    out = run_llm(s, trace)
    if out is not None and not s.stuck():
        return out
    if out is None:
        reason = trace.steps[-1].get("why", "") if trace.steps else ""
    else:                                                       # LLM stopped with cars left over
        reason = f"LLM finished with {len(s.stuck())} car(s) still stuck"
    notes = out.get("agent_notes", "") if out else ""
    trace.add("takeover", why=f"{reason}; rule-based playbook continues from the current state")
    out = run_rules(s, trace)
    out.update(driver="llm+rules", fallback_reason=reason, agent_notes=notes)
    return out


# --- results --------------------------------------------------------------------
def summarize(s: Session) -> str:
    parts = []
    for d in s.decisions:
        o = d.option
        if d.status == "applied":
            parts.append(f"{d.ro}: {o['title']} (ready {o['ready']}, ${o['true_cost_usd']}).")
        elif d.status == "awaiting_customer":
            parts.append(f"{d.ro}: customer asked to choose (recommended: {o['title']}).")
        else:
            parts.append(f"{d.ro}: waiting for an advisor ({o['title']}).")
    shared = len(s.booked_runs)
    return " ".join(parts) + f" Courier runs booked: {shared}."


def _result(s: Session, trace: Trace, driver: str, summary: str, notes: str = "") -> dict:
    """summary: written by code from what actually happened (always true).
    agent_notes: the LLM's own write-up, shown as notes, never as the record."""
    return {"driver": driver, "summary": summary, "agent_notes": notes, "steps": trace.steps,
            "decisions": [d.__dict__ for d in s.decisions], "ms": trace.steps[-1]["t_ms"] if trace.steps else 0}
