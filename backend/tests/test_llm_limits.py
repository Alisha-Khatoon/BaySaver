"""The free AI tier allows 8,000 tokens a minute; one agent run sends more. The client must
wait out per-minute limits (so the AI finishes the run) but give up at once on a daily limit."""
import io
import json
import urllib.error
from email.message import Message

from app.agent import llm


def _429(body: str, wait: str = "2"):
    h = Message()
    h["retry-after"] = wait
    return urllib.error.HTTPError("u", 429, "Too Many Requests", h, io.BytesIO(body.encode()))


def _ok():
    return io.BytesIO(json.dumps({"choices": [{"message": {"role": "assistant", "content": "hi"}}]}).encode())


def test_waits_out_the_per_minute_limit(monkeypatch):
    replies = [_429("tokens per minute (TPM)"), _429("tokens per minute (TPM)"), None]
    slept = []
    monkeypatch.setattr(llm, "LLM_API_KEY", "test")
    monkeypatch.setattr(llm.time, "sleep", slept.append)

    def fake(req, timeout):
        r = replies.pop(0)
        if r is not None:
            raise r
        return _ok()
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake)
    assert llm.chat([{"role": "user", "content": "x"}])["content"] == "hi"
    assert len(slept) == 2 and llm.last_error == ""


def test_gives_up_at_once_on_the_daily_limit(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "LLM_API_KEY", "test")
    monkeypatch.setattr(llm.time, "sleep", lambda s: calls.append("slept"))

    def fake(req, timeout):
        calls.append("call")
        raise _429("Rate limit reached ... on tokens per day (TPD): Limit 200000")
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake)
    assert llm.chat([{"role": "user", "content": "x"}]) is None
    assert calls == ["call"] and "per day" in llm.last_error
