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
