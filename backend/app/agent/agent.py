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
  have a strong reason not to (any other choice goes to a human advisor).
- Decide cars ONE AT A TIME: each commit changes stock and the board, so always call
  find_options again for the next car rather than reusing old results.
- Afterwards call check_upcoming_bookings, then finish with a short summary.
Never invent times, prices or parts; only use what the tools return."""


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
def run_llm(s: Session) -> dict | None:
    trace = Trace()
    msgs = [{"role": "system", "content": SYSTEM.format(now=clock(s.now))},
            {"role": "user", "content": "New disruption reported. Please handle today's stuck cars."}]
    for _ in range(AGENT_MAX_STEPS):
        reply = llm.chat(msgs, SCHEMAS)
        if reply is None:
            return None                                        # LLM down: caller falls back to rules
        msgs.append({k: v for k, v in reply.items() if k in ("role", "content", "tool_calls")})
        calls = reply.get("tool_calls") or []
        if reply.get("content"):
            trace.add("thought", text=reply["content"])
        if not calls:
            break
        for c in calls:
            name = c["function"]["name"]
            try:
                args = json.loads(c["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            if name == "finish":
                trace.add("finish", summary=args.get("summary", ""))
                return _result(s, trace, "llm", args.get("summary", ""))
            out = _call(s, trace, name, args)
            msgs.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(out, default=str)})
    trace.add("stopped", why=f"step limit ({AGENT_MAX_STEPS}) reached")
    return _result(s, trace, "llm", "Stopped at the step limit; remaining cars need an advisor.")


# --- driver 2: the fixed playbook ----------------------------------------------------
def run_rules(s: Session) -> dict:
    trace = Trace()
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


def run(s: Session) -> dict:
    """Use the LLM when configured; otherwise (or if it fails) the playbook."""
    if llm.available():
        out = run_llm(s)
        if out is not None:
            return out
    out = run_rules(s)
    out["fallback_reason"] = llm.last_error or "no LLM configured"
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


def _result(s: Session, trace: Trace, driver: str, summary: str) -> dict:
    return {"driver": driver, "summary": summary, "steps": trace.steps,
            "decisions": [d.__dict__ for d in s.decisions], "ms": trace.steps[-1]["t_ms"] if trace.steps else 0}
