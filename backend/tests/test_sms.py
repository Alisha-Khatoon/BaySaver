"""SMS delivery: simulated by default, Twilio only to the team's demo phone.

Run from the backend folder:  python -m pytest tests -q
"""
import io
import json

from app import config
from app.agent import sms


def test_simulated_without_twilio_settings(monkeypatch):
    monkeypatch.setattr(config, "TWILIO_SID", "")
    assert sms.send("hi")["channel"] == "simulated"


def test_twilio_sends_only_to_the_demo_phone(monkeypatch):
    for k, v in {"TWILIO_SID": "AC1", "TWILIO_TOKEN": "t", "TWILIO_FROM": "+15550001",
                 "TWILIO_TO_OVERRIDE": "+919876543210"}.items():
        monkeypatch.setattr(config, k, v)
    sent = {}

    def fake_urlopen(req, timeout):
        sent["body"] = req.data.decode()
        return io.BytesIO(json.dumps({"sid": "SM123"}).encode())
    monkeypatch.setattr(sms.urllib.request, "urlopen", fake_urlopen)
    out = sms.send("Your car is ready")
    assert out == {"channel": "twilio", "to": "+91******3210", "sid": "SM123"}
    assert "To=%2B919876543210" in sent["body"]                    # the demo phone, never a customer's


def test_whatsapp_sandbox_channel(monkeypatch):
    for k, v in {"TWILIO_SID": "AC1", "TWILIO_TOKEN": "t", "TWILIO_FROM": "+14155238886",
                 "TWILIO_TO_OVERRIDE": "+919876543210", "TWILIO_CHANNEL": "whatsapp"}.items():
        monkeypatch.setattr(config, k, v)
    sent = {}

    def fake_urlopen(req, timeout):
        sent["body"] = req.data.decode()
        return io.BytesIO(json.dumps({"sid": "SM9"}).encode())
    monkeypatch.setattr(sms.urllib.request, "urlopen", fake_urlopen)
    assert sms.send("hi")["channel"] == "whatsapp"
    assert "From=whatsapp%3A%2B14155238886" in sent["body"] and "To=whatsapp%3A%2B919876543210" in sent["body"]


def test_mask_hides_phone_numbers():
    assert sms.mask("+91 98765 43210") == "+91******3210"


def test_trial_whatsapp_sends_template_not_text(monkeypatch):
    """Trial accounts reject free text with error 21654, so a template SID replaces Body."""
    for k, v in {"TWILIO_SID": "AC1", "TWILIO_TOKEN": "t", "TWILIO_FROM": "+17372212163",
                 "TWILIO_TO_OVERRIDE": "+919876543210", "TWILIO_CHANNEL": "whatsapp",
                 "TWILIO_CONTENT_SID": "HX123", "TWILIO_CONTENT_VARIABLES": '{"1":"12/9","2":"11am"}'}.items():
        monkeypatch.setattr(config, k, v)
    sent = {}

    def fake_urlopen(req, timeout):
        sent["body"] = req.data.decode()
        return io.BytesIO(json.dumps({"sid": "SM7"}).encode())
    monkeypatch.setattr(sms.urllib.request, "urlopen", fake_urlopen)
    assert sms.send("long text")["channel"] == "whatsapp"
    assert "ContentSid=HX123" in sent["body"] and "ContentVariables=" in sent["body"]
    assert "Body=" not in sent["body"]


def test_callmebot_demo_channel(monkeypatch):
    """Free demo route: WhatsApp with the full text to the team's own phone."""
    monkeypatch.setattr(config, "CALLMEBOT_PHONE", "+91 98765 43210")
    monkeypatch.setattr(config, "CALLMEBOT_APIKEY", "123456")
    sent = {}

    def fake_urlopen(req, timeout):
        sent["url"] = req.full_url
        return io.BytesIO(b"<p>Message queued. You will receive it in a few seconds.</p>")
    monkeypatch.setattr(sms.urllib.request, "urlopen", fake_urlopen)
    out = sms.send("Your car is ready at 11:00 AM")
    assert out["channel"] == "whatsapp" and out["to"] == "+91******3210"
    assert "phone=%2B919876543210" in sent["url"] and "Your+car+is+ready" in sent["url"]


def test_telegram_demo_channel(monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(config, "TELEGRAM_CHAT_ID", "555")
    sent = {}

    def fake_urlopen(req, timeout):
        sent["url"], sent["body"] = req.full_url, req.data.decode()
        return io.BytesIO(json.dumps({"ok": True}).encode())
    monkeypatch.setattr(sms.urllib.request, "urlopen", fake_urlopen)
    assert sms.send("Your car is ready")["channel"] == "telegram"
    assert sent["url"].endswith("/bot123:abc/sendMessage") and "chat_id=555" in sent["body"]
