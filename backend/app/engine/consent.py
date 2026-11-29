"""3-tier consent policy: who has to approve a change to a customer's repair.

Grounded in California BAR rules (written/electronic authorization before work,
and again before anything beyond the authorized estimate) and in service-drive
practice (update the customer once a delay passes ~30 min).

  auto         nothing the customer agreed to changes        -> just do it
  auto_notify  small delay (<= 30 min), same price and parts -> do it, text the new time
  ask          bigger delay, higher price, different part,   -> SMS: one recommendation,
               or pushed to another day                         one alternative; wait for reply

Costs the dealer absorbs (courier, internal transfer) never need consent:
only changes to what the customer pays, gets, or when they get it.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..config import AUTO_NOTIFY_MAX_LATE_MIN, DAY_MINUTES

AUTO, AUTO_NOTIFY, ASK = "auto", "auto_notify", "ask"


@dataclass
class Change:
    ro: str
    new_ready: int | None             # new ready time (None = can't finish today)
    promised: int                     # what the customer was told
    customer_price_delta: float = 0   # + means the customer pays more ($0 for warranty)
    part_substitution: bool = False   # e.g. aftermarket instead of the OEM part they authorised


def consent_tier(c: Change) -> tuple[str, str]:
    """Return (tier, reason in plain words)."""
    if c.new_ready is None or c.new_ready > DAY_MINUTES:
        return ASK, "car can't be ready today"
    if c.customer_price_delta > 0:
        return ASK, f"price goes up ${c.customer_price_delta:.0f}"
    if c.part_substitution:
        return ASK, "different part from the one authorised"
    late = c.new_ready - c.promised
    if late > AUTO_NOTIFY_MAX_LATE_MIN:
        return ASK, f"{late} min later than promised"
    if late > 0:
        return AUTO_NOTIFY, f"{late} min later than promised (within tolerance)"
    return AUTO, "promise, price and parts unchanged"
