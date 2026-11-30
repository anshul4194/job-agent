import pytest

from jobagent.db import MemoryStore


@pytest.fixture
def store() -> MemoryStore:
    return MemoryStore()


class OutsideWorld(RuntimeError):
    """A test tried to reach a browser, LLM, Telegram, Gmail or a web page."""


def _refuse(what: str):
    def boom(*a, **k):
        raise OutsideWorld(f"test tried to use {what}; monkeypatch it")

    return boom


@pytest.fixture(autouse=True)
def no_outside_world(monkeypatch, tmp_path):
    """Every test runs sealed off: no Chrome, no Gemini, no Telegram, no Gmail, no HTTP.

    Tests that need one of these monkeypatch the specific function they exercise.
    Local state files (LinkedIn budget, Telegram offset) go to a temp folder.
    """
    import httpx

    import jobagent.agents.safety_guard.guard as guard
    import jobagent.agents.scout.agent as scout_agent
    import jobagent.agents.scout.sources.gmail as gmail_source
    import jobagent.browser as browser_pkg
    import jobagent.browser.session as session
    import jobagent.llm as llm
    import jobagent.notify.telegram as telegram
    from jobagent.browser import budget, human
    from jobagent.notify import commands

    monkeypatch.setattr(httpx.Client, "send", _refuse("HTTP"))
    monkeypatch.setattr(httpx.AsyncClient, "send", _refuse("HTTP"))
    monkeypatch.setattr(session, "open_browser", _refuse("the browser"))
    monkeypatch.setattr(browser_pkg, "open_browser", _refuse("the browser"))
    monkeypatch.setattr(scout_agent, "collect_from", _refuse("a Scout source"))
    monkeypatch.setattr(llm, "gemini_json", _refuse("Gemini"))
    monkeypatch.setattr(gmail_source, "fetch_messages", _refuse("Gmail"))
    monkeypatch.setattr(telegram, "send", lambda text: False)
    monkeypatch.setattr(telegram, "get_updates", lambda offset=None: [])
    monkeypatch.setattr(guard, "_expand_once", _refuse("a short-link lookup"))
    monkeypatch.setattr(guard, "_safe_browsing", lambda urls: set())
    monkeypatch.setattr(guard, "_cache", {})
    monkeypatch.setattr(human, "FAST", True)
    monkeypatch.setattr(budget, "STATE_DIR", tmp_path)
    monkeypatch.setattr(commands, "OFFSET_PATH", tmp_path / "telegram_offset.json")


@pytest.fixture
def pstore(store) -> MemoryStore:
    """A MemoryStore with a synthetic profile, resume and company tiers."""
    from samples import sample_profile, sample_resume

    store.save_profile(sample_profile(), sample_resume())
    store.save_company_tiers(
        [{"name": "Google", "tier": 1, "aliases": []}, {"name": "Razorpay", "tier": 2, "aliases": []}]
    )
    return store


@pytest.fixture
def ctx(store):
    from jobagent.agents.base import AgentContext
    from jobagent.config import get_settings

    return AgentContext(store=store, settings=get_settings(), worker="test")
