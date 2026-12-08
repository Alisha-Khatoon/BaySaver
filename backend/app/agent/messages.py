"""Customer SMS: written by the LLM when available, always checked, template otherwise.

The LLM is good at warm, clear wording. It is NOT trusted with facts. So:
  1. we hand it the facts (times, prices, part) and ask for a short SMS,
  2. a guard pulls every time and $ amount out of its reply and checks each one
     appears in the facts we gave it,
  3. if anything doesn't match (a "hallucinated" 3:30 PM, a made-up price), or
     there's no LLM, we send the plain template instead.
So a customer can never be told a time or price the system didn't decide.
"""
from __future__ import annotations

import re

from ..config import DEALER_NAME, clock
from . import llm

TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\s?[AP]M\b", re.I)
MONEY_RE = re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?")


def when(minute: int, dow: int = 0) -> str:
    """Customer-friendly time: '3:45 PM', 'tomorrow 9:15 AM', 'Thursday', 'in about 3 weeks'."""
    days, t = divmod(minute, 24 * 60)
    if days == 0:
        return clock(t)
    if days == 1:
        return f"tomorrow {clock(t)}"
    if days < 7:
        return ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][(dow + days) % 7]
    return f"in about {round(days / 7)} weeks"


def template(kind: str, f: dict) -> str:
    first = f["customer"].split()[0]
    if kind == "early":
        return (f"Hi {first}, good news: your {f['vehicle']} will be ready by {f['ready']}, "
                f"ahead of the {f['promised']} we promised. - {f['dealer']}")
    if kind == "delay":
        return (f"Hi {first}, an update on your {f['vehicle']}: it will be ready by {f['ready']} instead of "
                f"{f['promised']}. Sorry for the change. - {f['dealer']}")
    if kind == "ask":
        lines = " ".join(f"Reply {i}: {c}." for i, c in enumerate(f["choices"], 1))
        return f"Hi {first}, about your {f['vehicle']}: {f['situation']} {lines} - {f['dealer']}"
    raise ValueError(kind)


def facts_ok(text: str, facts: dict) -> bool:
    """Every time and price in the text must appear somewhere in the facts."""
    allowed = " ".join(str(v) for v in facts.values()).replace(" ", "").upper()
    for found in TIME_RE.findall(text) + MONEY_RE.findall(text):
        if found.replace(" ", "").upper() not in allowed:
            return False
    return True


def compose(kind: str, facts: dict) -> dict:
    """Return {"text", "by": "llm" | "template", "kind"}."""
    plain = template(kind, facts)
    prompt = ("Rewrite this text message the way a busy car-service advisor would type it: short, plain, "
              "friendly but not gushing. No exclamation marks, no emojis, no corporate phrases like "
              "'we apologize for any inconvenience'. Under 240 characters. "
              "Use ONLY these facts; do not add times, prices or promises. Keep any 'Reply 1/2' "
              f"instructions exactly.\nFacts: {facts}\nDraft: {plain}\nReply with the message text only.")
    text = llm.complete(prompt)
    if text and len(text) <= 400 and facts_ok(text, facts):
        return {"text": text.strip().strip('"'), "by": "llm", "kind": kind}
    return {"text": plain, "by": "template", "kind": kind}


def for_decision(ro, opt, dealer: str = DEALER_NAME) -> dict | None:
    """Pick the right message for a decision (or none if nothing changes for the customer)."""
    r = opt.result
    f = {"customer": ro.customer, "vehicle": ro.vehicle, "ready": r["ready_label"],
         "promised": clock(ro.promised), "dealer": dealer}
    if r["consent"] == "ask":
        return None                                    # built by the agent with real choices
    if r["ready"] < ro.promised - 60:
        return compose("early", f)
    if r["ready"] > ro.promised:
        return compose("delay", f)
    return None
