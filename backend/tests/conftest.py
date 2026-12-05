"""Tests always run offline: even if backend/.env has a real API key, no test
calls the real LLM (that would be slow, cost tokens and make results vary)."""
import pytest

from app.agent import llm


@pytest.fixture(autouse=True, scope="session")
def offline_llm():
    saved, llm.LLM_API_KEY = llm.LLM_API_KEY, ""
    yield
    llm.LLM_API_KEY = saved
