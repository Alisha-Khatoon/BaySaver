"""Is the LLM set up? Prints exactly what's wrong if not.

Run from the backend folder:  python -m tests.check_llm
"""
from pathlib import Path

from app import config
from app.agent import llm

env = Path(config.__file__).resolve().parent.parent / ".env"
print(f".env file at {env}: {'found' if env.exists() else 'NOT FOUND'}")
if not env.exists():
    near = [p.name for p in env.parent.iterdir() if p.name.startswith(".env")]
    if near:
        print(f"  similar files here: {near}  (Windows may have saved it as .env.txt)")
key = config.LLM_API_KEY
print(f"API key loaded: {'yes (' + key[:4] + '...' + key[-4:] + ')' if key else 'NO'}")
print(f"endpoint: {config.LLM_BASE_URL}   model: {config.LLM_MODEL}")
reply = llm.chat([{"role": "user", "content": "Reply with just the word: ready"}])
print("test call:", repr(reply.get("content")) if reply else f"FAILED -> {llm.last_error}")
