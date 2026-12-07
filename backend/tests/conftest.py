"""Tests always run offline: even if backend/.env has a real API key, no test
calls the real LLM (that would be slow, cost tokens and make results vary)."""
import pytest

from app.agent import llm


@pytest.fixture(autouse=True, scope="session")
def offline_llm():
    saved, llm.LLM_API_KEY = llm.LLM_API_KEY, ""
    yield
    llm.LLM_API_KEY = saved


@pytest.fixture(autouse=True, scope="session")
def overrides_only_by_default():
    """Most tests check what the engine does; approval mode has its own tests,
    which pass approval="every_change" explicitly."""
    from app.agent import state
    saved, state.APPROVAL_DEFAULT = state.APPROVAL_DEFAULT, "overrides_only"
    yield
    state.APPROVAL_DEFAULT = saved
