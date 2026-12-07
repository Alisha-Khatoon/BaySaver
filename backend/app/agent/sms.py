"""Deliver customer SMS: a real text through Twilio when configured, otherwise simulated.

Safety by design: the demo data is synthetic, so a text NEVER goes to a customer's
number. With Twilio set up, every message goes to one phone the team controls
(TWILIO_TO), which is how the live "magic moment" works on stage.

Set in backend/.env (from a free Twilio trial account):
    TWILIO_ACCOUNT_SID=AC...   TWILIO_AUTH_TOKEN=...   TWILIO_FROM=+1...   TWILIO_TO=+91...
    TWILIO_CHANNEL=whatsapp    (optional: send through the WhatsApp Sandbox instead of SMS.
                                Trial SMS only reaches US numbers; the Sandbox reaches India.)
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from .. import config


def enabled() -> bool:
    return all((config.TWILIO_SID, config.TWILIO_TOKEN, config.TWILIO_FROM, config.TWILIO_TO_OVERRIDE))


def mask(phone: str) -> str:
    """+91 98765 43210 -> +91******3210 (for logs and the audit trail)."""
    digits = "".join(c for c in phone if c.isdigit() or c == "+")
    return digits[:3] + "*" * max(0, len(digits) - 7) + digits[-4:] if len(digits) > 7 else "****"


def send(text: str) -> dict:
    """Returns {"channel": "twilio" | "simulated", "to": masked, ...}. Never raises."""
    if not enabled():
        return {"channel": "simulated", "to": "demo screen"}
    url = f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_SID}/Messages.json"
    wa = "whatsapp:" if config.TWILIO_CHANNEL == "whatsapp" else ""
    body = urllib.parse.urlencode({"From": wa + config.TWILIO_FROM, "To": wa + config.TWILIO_TO_OVERRIDE,
                                   "Body": text[:1500]}).encode()
    auth = base64.b64encode(f"{config.TWILIO_SID}:{config.TWILIO_TOKEN}".encode()).decode()
    req = urllib.request.Request(url, data=body, headers={"Authorization": f"Basic {auth}",
                                                          "User-Agent": "BaySaver/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            sid = json.loads(resp.read()).get("sid", "")
        return {"channel": "whatsapp" if wa else "twilio", "to": mask(config.TWILIO_TO_OVERRIDE), "sid": sid}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"channel": "simulated", "to": "demo screen", "error": f"Twilio: {e}"[:200]}
