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


@pytest.fixture(autouse=True, scope="session")
def no_real_messages():
    """Even if backend/.env has Twilio set up, tests never text a real phone
    (that would use up the free trial messages). SMS tests set fake values themselves."""
    from app import config
    keys = ["TWILIO_SID", "TWILIO_TOKEN", "TWILIO_FROM", "TWILIO_TO_OVERRIDE",
            "TWILIO_CHANNEL", "TWILIO_CONTENT_SID", "TWILIO_CONTENT_VARIABLES",
            "CALLMEBOT_PHONE", "CALLMEBOT_APIKEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]
    saved = {k: getattr(config, k) for k in keys}
    for k in keys:
        setattr(config, k, "sms" if k == "TWILIO_CHANNEL" else "")
    yield
    for k, v in saved.items():
        setattr(config, k, v)


@pytest.fixture(autouse=True, scope="session")
def no_warm_up():
    """The startup warm-up plays a whole demo day: tests don't need it."""
    from app import config
    config.WARM_UP = False
    yield
