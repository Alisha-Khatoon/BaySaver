"""A tiny client for any OpenAI-compatible chat API (Groq by default).

Standard library only (no SDK), so it's easy to read and has no version pins.
Every call can fail (no key, no network, rate limit): callers get None and fall
back to the rule-based path, so the product never depends on the LLM being up.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from ..config import LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, LLM_TIMEOUT_S

_override = None          # tests plug a fake model in here
last_error = ""           # why the last call failed (shown in the agent's result)
MAX_RATE_WAIT_S = 60.0    # how long one call may wait out per-minute rate limits


def available() -> bool:
    return _override is not None or bool(LLM_API_KEY)


def chat(messages: list[dict], tools: list[dict] | None = None) -> dict | None:
    """One chat turn. Returns the assistant message dict, or None on any failure."""
    global last_error
    if _override is not None:
        return _override(messages, tools)
    if not LLM_API_KEY:
        last_error = "no API key found (set GROQ_API_KEY in backend/.env)"
        return None
    # Free tiers cap tokens per minute, and Groq counts the reply budget too, so keep
    # the budget tight and (for gpt-oss) the hidden reasoning short.
    body = {"model": LLM_MODEL, "messages": messages, "temperature": 0, "max_tokens": 700}
    if "gpt-oss" in LLM_MODEL:
        body["reasoning_effort"] = "low"
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    req = urllib.request.Request(f"{LLM_BASE_URL}/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {LLM_API_KEY}",
                                          "Content-Type": "application/json",
                                          "Accept": "application/json",
                                          # Groq sits behind Cloudflare, which blocks Python's default
                                          # "Python-urllib" user agent (error 1010). Name ourselves.
                                          "User-Agent": "BaySaver/1.0"})
    # Free tier: 8,000 tokens a minute, and one agent run sends far more than that. When Groq
    # says "wait N seconds", wait and try again (up to a minute in total), so the run finishes
    # with the AI instead of falling back. A daily limit can't be waited out: give up at once.
    waited = 0.0
    for attempt in range(1, 7):
        try:
            with urllib.request.urlopen(req, timeout=LLM_TIMEOUT_S) as resp:
                last_error = ""
                return json.loads(resp.read())["choices"][0]["message"]
        except urllib.error.HTTPError as e:               # the API answered with an error
            detail = e.read().decode(errors="ignore")[:300]
            last_error = f"HTTP {e.code} from {LLM_BASE_URL}: {detail}"
            if e.code == 429 and "per day" not in detail:
                pause = min(float(e.headers.get("retry-after", 5) or 5) + 0.5, 20)
                if waited + pause <= MAX_RATE_WAIT_S:
                    time.sleep(pause)
                    waited += pause
                    continue
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_error = f"couldn't reach {LLM_BASE_URL}: {e}"
        except (KeyError, ValueError) as e:
            last_error = f"unexpected reply format: {e}"
        break
    return None


def complete(prompt: str) -> str | None:
    msg = chat([{"role": "user", "content": prompt}])
    return (msg or {}).get("content") or None
