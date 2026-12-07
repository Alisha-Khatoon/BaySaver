"""The agent's tools: the ONLY ways it can see or change the shop.

Bounded autonomy, enforced here in code rather than by asking the LLM nicely:
  * It can look (list_stuck_cars, check_part, find_options, check_bookings).
  * It can only commit an option that find_options produced for that car,
    which the solver planned, the validator passed and the cost model priced.
    It can't invent an option, a time or a price.
  * If it picks something other than the engine's choice, nothing changes:
    the decision waits for an advisor (human in the loop for overrides).
  * If the customer must consent (3-tier policy), nothing changes until they
    reply: we text them the recommendation and one alternative.
"""
from __future__ import annotations

from ..config import DAY_MINUTES, DEALER_NAME, clock
from ..data.catalog import STORES
from ..engine.options import recover
from ..ml import eta_fn, get_models
from ..ml.readiness import check_bookings
from . import messages, sms
from .state import Decision, Session


def list_stuck_cars(s: Session) -> dict:
    return {"now": clock(s.now), "stuck": s.stuck()}


def check_part(s: Session, part: str) -> dict:
    inv = s.day.inventory
    stock = {st["name"]: inv[st["id"]].get(part, 0) for st in STORES}
    promised_to = [ro for ro, parts in s.reserved.items() if part in parts]
    orders = [{"ro": o["ro"], "status": o["status"], "note": o.get("note", "")}
              for o in s.day.open_orders if o["part"] == part]
    return {"part": part, "stock": stock, "our_shelf_promised_to": promised_to, "open_orders": orders}


def find_options(s: Session, ro: str, pending_ok: bool = False, only_key: str | None = None) -> dict:
    """pending_ok: also re-price a car already decided but not applied yet
    (waiting for the customer or an advisor). The agent itself never uses it."""
    stuck = {c["ro"]: c["part"] for c in s.stuck()}
    part = stuck.get(ro) or (s.part_for(ro) if pending_ok else None)
    if part is None:
        return {"error": f"{ro} isn't stuck (or already decided)"}
    eta, _ = get_models()
    r = recover(s.day.ros[ro], part, s.day, s.now, s.reserved, s.jobs,
                eta_days=eta_fn(eta, s.dow), booked_runs=s.booked_runs,
                keep=(lambda o: option_key(o) == only_key) if only_key else None)
    s.last_options[ro] = {o.id: o for o in r["options"]}
    s.last_options[ro]["_best"] = r["best"]
    s.last_options[ro]["_version"] = s.version          # the shop state these options were priced on
    shown = [o for o in r["options"] if o.result["ok"]][:4]   # top valid ones: keeps the prompt small
    rob = s.day.ros[ro]
    return {"ro": ro, "customer": rob.customer, "vehicle": rob.vehicle,
            "engine_pick": r["best"].id if r["best"] else None,
            "options": [_summary(o) for o in shown],
            "hidden_options": len(r["options"]) - len(shown),
            "rule": "keep every promise first, then lowest true cost"}


def option_key(o) -> str:
    """What an option IS (not its wording or price), so it can be found again after re-pricing."""
    return f"{o.kind}|{o.part}|{o.borrow_from or ''}|{o.courier[0] if o.courier else ''}"


def _summary(o) -> dict:
    x = o.result
    return {"id": o.id, "key": option_key(o), "title": o.title, "valid": x["ok"], "ready": x["ready_label"],
            "true_cost_usd": x["true_cost"], "broken_promises": x["broken_promises"],
            "other_customers_made_late": x["knock_on_late"], "customer_consent": x["consent"],
            "note": o.note}


def commit_option(s: Session, ro: str, option_id: str, reason: str) -> dict:
    last = next((d for d in reversed(s.decisions) if d.ro == ro), None)
    if last is not None and last.status not in ("rejected",):   # the AI repeated itself: no duplicates
        return {"error": f"{ro} already has a decision ({last.status.replace('_', ' ')}). "
                         f"Don't commit it again; move on to the next stuck car."}
    opts = s.last_options.get(ro)
    if not opts or option_id not in opts:
        return {"error": f"{option_id} isn't one of the options found for {ro}. Call find_options first."}
    if opts["_version"] != s.version:                   # another decision changed stock or the board
        return {"error": f"options for {ro} are out of date (another car was decided since). "
                         f"Call find_options again."}
    opt, best = opts[option_id], opts["_best"]
    reason = (reason or "").strip()
    if not reason:
        if best is not None and opt.id == best.id:
            reason = "engine pick: keeps promises at the lowest true cost"
        else:                                           # an override must say why
            return {"error": "choosing something other than engine_pick needs a reason for the advisor"}
    if not opt.result["ok"]:
        return {"error": f"{option_id} failed validation: {[e['code'] for e in opt.result['errors']]}"}
    rob = s.day.ros[ro]
    summary = _summary(opt)
    if best is None or opt.id != best.id:                    # override: a person must agree
        s.decisions.append(Decision(ro, summary, "awaiting_advisor", opt.result["consent"], reason))
        s.log("agent", "proposed an override", ro, option=opt.title, reason=reason)
        return {"status": "awaiting_advisor", "why": "differs from the engine's pick; an advisor must approve"}
    if s.approval == "every_change":                         # one-tap approval by the advisor
        s.decisions.append(Decision(ro, summary, "proposed", opt.result["consent"], reason))
        s.log("agent", "proposed", ro, option=opt.title, true_cost=opt.result["true_cost"])
        return {"status": "proposed", "customer": rob.customer,
                "why": "waiting for the advisor's one-tap approval"}
    return finalize(s, ro, opt, reason)


def finalize(s: Session, ro: str, opt, reason: str, decision: Decision | None = None,
             actor: str = "agent") -> dict:
    """Make an approved choice real: ask the customer if the consent policy says so,
    otherwise apply it to the shop and text the customer. Used by the agent (no
    approval needed) and by the advisor's one-tap approve."""
    rob = s.day.ros[ro]
    summary = _summary(opt)
    d = decision or Decision(ro, summary, "", opt.result["consent"], reason)
    if decision is None:
        s.decisions.append(d)
    d.option = summary
    opts = s.last_options.get(ro, {})
    if opt.result["consent"] == "ask":
        alt = next((o for k, o in opts.items() if not k.startswith("_") and o is not opt and o.result.get("ok")), None)
        facts = {"customer": rob.customer, "vehicle": rob.vehicle, "dealer": DEALER_NAME,
                 "situation": _situation(rob, opt, s.dow),
                 "choices": [_choice(opt, s.dow, recommended=True)]
                            + [_choice(alt, s.dow) if alt else "call me, I'd like to talk to my advisor"]}
        msg = messages.compose("ask", facts)
        msg["delivery"] = sms.send(msg["text"])
        d.status, d.consent, d.message = "awaiting_customer", "ask", msg
        s.log(actor, "asked the customer", ro, option=opt.title, sms=msg["delivery"]["channel"])
        return {"status": "awaiting_customer", "customer": rob.customer, "vehicle": rob.vehicle,
                "sms": msg["text"]}
    s.apply(ro, opt)
    msg = messages.for_decision(rob, opt)
    if msg:
        msg["delivery"] = sms.send(msg["text"])
    d.status, d.message = "applied", msg
    s.log(actor, "applied", ro, option=opt.title, ready=opt.result["ready_label"],
          true_cost=opt.result["true_cost"], sms=msg["delivery"]["channel"] if msg else None)
    return {"status": "applied", "customer": rob.customer, "vehicle": rob.vehicle,
            "ready": opt.result["ready_label"], "note": "scheduled, not yet repaired",
            "sms": msg["text"] if msg else None}


def _situation(ro, opt, dow: int) -> str:
    ready = messages.when(opt.result["ready"], dow)
    if opt.kind == "BACKORDER":
        return (f"the part for your safety recall is on national backorder, expected {ready}. "
                f"For your safety we recommend keeping the car with us; we'll give you a loaner "
                f"at no cost until it's fixed.")
    if opt.arrival < DAY_MINUTES:                       # part comes today, the repair just won't fit
        return (f"the part arrives today at {clock(opt.arrival)}, but the repair can't be finished "
                f"by {clock(ro.promised)}.")
    return f"we can't get the part in time for {clock(ro.promised)} today."


def _choice(o, dow: int, recommended: bool = False) -> str:
    x = o.result
    what = {"BACKORDER": "keep the car here with a free loaner until the part arrives",
            "ORDER": "order the part" + (" (aftermarket)" if o.grade == "aftermarket" else ""),
            "RUSH": "rush-order the OEM part", "TRANSFER": "transfer the part from another store"}.get(o.kind, o.title)
    extra = f", ${abs(o.customer_delta):.0f} {'less' if o.customer_delta < 0 else 'more'}" if o.customer_delta else ""
    ready = "" if o.kind == "BACKORDER" else f", ready {messages.when(x['ready'], dow)}"
    return f"{what}{ready}{extra}" + (" (recommended)" if recommended else "")


def check_upcoming_bookings(s: Session) -> dict:
    eta, likely = get_models()
    checks = check_bookings(s.day.bookings, eta, likely, s.day.inventory, s.reserved, s.dow)
    return {"at_risk": [{k: c[k] for k in ("booking", "customer", "vehicle", "when", "readiness", "actions")}
                        for c in checks if c["at_risk"]],
            "secured": [{k: c[k] for k in ("booking", "customer", "vehicle", "when", "actions")} for c in checks
                        if not c["at_risk"] and c["actions"]]}


# --- what the LLM is told about each tool (OpenAI tool-calling format) ------------------
def _tool(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


SCHEMAS = [
    _tool("list_stuck_cars", "List cars that can't proceed because a part is missing."),
    _tool("check_part", "Stock of a part at every store, who it is promised to, and open orders.",
          {"part": {"type": "string"}}, ["part"]),
    _tool("find_options", "Find, plan, validate and price every recovery option for one stuck car. "
          "Returns the engine's pick under the rule: keep promises first, then lowest true cost.",
          {"ro": {"type": "string"}}, ["ro"]),
    _tool("commit_option", "Commit one option returned by find_options. Choosing anything other than "
          "engine_pick sends it to an advisor instead of applying it.",
          {"ro": {"type": "string"}, "option_id": {"type": "string"},
           "reason": {"type": "string", "description": "one sentence for the advisor"}},
          ["ro", "option_id", "reason"]),
    _tool("check_upcoming_bookings", "Check the coming days' appointments for parts that won't be ready."),
    _tool("finish", "End the run with a short summary for the service manager.",
          {"summary": {"type": "string"}}, ["summary"]),
]

FUNCS = {"list_stuck_cars": list_stuck_cars, "check_part": check_part, "find_options": find_options,
         "commit_option": commit_option, "check_upcoming_bookings": check_upcoming_bookings}
