"""A tiny client for any OpenAI-compatible chat API (Groq by default).

Standard library only (no SDK), so it's easy to read and has no version pins.
Every call can fail (no key, no network, rate limit): callers get None and fall
back to the rule-based path, so the product never depends on the LLM being up.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from ..config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT_S

_override = None          # tests plug a fake model in here


def available() -> bool:
    return _override is not None or bool(LLM_API_KEY)


def chat(messages: list[dict], tools: list[dict] | None = None) -> dict | None:
    """One chat turn. Returns the assistant message dict, or None on any failure."""
    if _override is not None:
        return _override(messages, tools)
    if not LLM_API_KEY:
        return None
    body = {"model": LLM_MODEL, "messages": messages, "temperature": 0}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    req = urllib.request.Request(f"{LLM_BASE_URL}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {LLM_API_KEY}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_S) as resp:
            return json.loads(resp.read())["choices"][0]["message"]
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError):
        return None


def complete(prompt: str) -> str | None:
    msg = chat([{"role": "user", "content": prompt}])
    return (msg or {}).get("content") or None
