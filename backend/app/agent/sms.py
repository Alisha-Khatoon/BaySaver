"""Deliver customer SMS: a real text through Twilio when configured, otherwise simulated.

Safety by design: the demo data is synthetic, so a text NEVER goes to a customer's
number. With Twilio set up, every message goes to one phone the team controls
(TWILIO_TO), which is how the live "magic moment" works on stage.

Set in backend/.env (from a free Twilio trial account):
    TWILIO_ACCOUNT_SID=AC...   TWILIO_AUTH_TOKEN=...   TWILIO_FROM=+1...   TWILIO_TO=+91...
    TWILIO_CONTENT_SID=HX...   (trial WhatsApp only: one of Twilio's templates from "Try out WhatsApp")
    Or, free for a demo:  TELEGRAM_BOT_TOKEN=...  TELEGRAM_CHAT_ID=...  (Telegram to your own phone)
    Or, free for a demo:  CALLMEBOT_PHONE=+91...  CALLMEBOT_APIKEY=...  (WhatsApp to your own phone)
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


def twilio_ready() -> bool:
    return all((config.TWILIO_SID, config.TWILIO_TOKEN, config.TWILIO_FROM, config.TWILIO_TO_OVERRIDE))


def callmebot_ready() -> bool:
    return bool(config.CALLMEBOT_PHONE and config.CALLMEBOT_APIKEY)


def telegram_ready() -> bool:
    return bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)


def enabled() -> bool:
    return twilio_ready() or telegram_ready() or callmebot_ready()


def mask(phone: str) -> str:
    """+91 98765 43210 -> +91******3210 (for logs and the audit trail)."""
    digits = "".join(c for c in phone if c.isdigit() or c == "+")
    return digits[:3] + "*" * max(0, len(digits) - 7) + digits[-4:] if len(digits) > 7 else "****"


def _clean(phone: str) -> str:
    """'whatsapp:+1 415-523 8886' -> '+14155238886' (spaces, dashes and a pasted prefix break Twilio)."""
    phone = phone.strip().removeprefix("whatsapp:")
    return "".join(c for c in phone if c.isdigit() or c == "+")


def send(text: str) -> dict:
    """Returns {"channel": "twilio" | "simulated", "to": masked, ...}. Never raises."""
    if twilio_ready():
        return _twilio(text)
    if telegram_ready():
        return _telegram(text)
    if callmebot_ready():
        return _callmebot(text)
    return {"channel": "simulated", "to": "demo screen"}


def _telegram(text: str) -> dict:
    """Demo channel: a Telegram bot messages the team's own phone. Free, instant, any text."""
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN.strip()}/sendMessage"
    body = urllib.parse.urlencode({"chat_id": config.TELEGRAM_CHAT_ID.strip(), "text": text[:4000]}).encode()
    req = urllib.request.Request(url, data=body, headers={"User-Agent": "BaySaver/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            ok = json.loads(resp.read()).get("ok")
        if ok:
            return {"channel": "telegram", "to": "team phone"}
        return {"channel": "simulated", "to": "demo screen", "error": "Telegram: not ok"}
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read()).get("description", str(e))
        except Exception:
            why = str(e)
        return {"channel": "simulated", "to": "demo screen", "error": f"Telegram: {why}"[:200]}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"channel": "simulated", "to": "demo screen", "error": f"Telegram: {e}"[:200]}


def telegram_chat_ids() -> list:
    """Setup helper: after you message your bot once, this lists the chat id to put in .env."""
    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN.strip()}/getUpdates"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "BaySaver/1.0"}), timeout=10) as r:
        updates = json.loads(r.read()).get("result", [])
    return sorted({(u["message"]["chat"]["id"], u["message"]["chat"].get("first_name", ""))
                   for u in updates if "message" in u})


def _callmebot(text: str) -> dict:
    """Demo channel: CallMeBot's free personal API sends a WhatsApp to the team's OWN phone,
    any text. (Twilio trial accounts only allow Twilio's sample messages.)"""
    q = urllib.parse.urlencode({"phone": _clean(config.CALLMEBOT_PHONE), "text": text[:1000],
                                "apikey": config.CALLMEBOT_APIKEY.strip()})
    req = urllib.request.Request(f"https://api.callmebot.com/whatsapp.php?{q}", headers={"User-Agent": "BaySaver/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            page = resp.read().decode(errors="ignore")
        if "queued" in page.lower() or "sent" in page.lower():
            return {"channel": "whatsapp", "to": mask(config.CALLMEBOT_PHONE), "via": "callmebot"}
        return {"channel": "simulated", "to": "demo screen", "error": "CallMeBot: " + " ".join(page.split())[:200]}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"channel": "simulated", "to": "demo screen", "error": f"CallMeBot: {e}"[:200]}


def _twilio(text: str) -> dict:
    url = f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_SID}/Messages.json"
    wa = "whatsapp:" if config.TWILIO_CHANNEL.strip().lower() == "whatsapp" else ""
    fields = {"From": wa + _clean(config.TWILIO_FROM), "To": wa + _clean(config.TWILIO_TO_OVERRIDE)}
    if wa and config.TWILIO_CONTENT_SID:
        # Twilio trial accounts refuse free text on WhatsApp (error 21654): only Twilio's own
        # templates go out. The phone then gets the template as a "you have a message" ping,
        # and the full text stays on the dashboard. With an upgraded account, leave this unset.
        fields["ContentSid"] = config.TWILIO_CONTENT_SID.strip()
        if config.TWILIO_CONTENT_VARIABLES:
            fields["ContentVariables"] = config.TWILIO_CONTENT_VARIABLES.strip()
    else:
        fields["Body"] = text[:1500]
    body = urllib.parse.urlencode(fields).encode()
    auth = base64.b64encode(f"{config.TWILIO_SID}:{config.TWILIO_TOKEN}".encode()).decode()
    req = urllib.request.Request(url, data=body, headers={"Authorization": f"Basic {auth}",
                                                          "User-Agent": "BaySaver/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            sid = json.loads(resp.read()).get("sid", "")
        return {"channel": "whatsapp" if wa else "twilio", "to": mask(config.TWILIO_TO_OVERRIDE), "sid": sid}
    except urllib.error.HTTPError as e:
        # Twilio explains every rejection in the response body: keep its code and message.
        try:
            info = json.loads(e.read())
            why = f"Twilio {info.get('code')}: {info.get('message')} ({info.get('more_info', '')})"
        except Exception:
            why = f"Twilio: {e}"
        return {"channel": "simulated", "to": "demo screen", "error": why[:300]}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"channel": "simulated", "to": "demo screen", "error": f"Twilio: {e}"[:200]}
