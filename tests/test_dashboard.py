"""Smoke test: every dashboard page renders against an in-memory store."""

import pytest

pytest.importorskip("streamlit")
from pathlib import Path  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("ALLOW_NO_AUTH", "1")
    monkeypatch.setenv("SUPABASE_URL", "")
    monkeypatch.setenv("SUPABASE_KEY", "")
    from jobagent.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def open_app() -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=60)
    # Replace the real .streamlit/secrets.toml so tests never reach live Supabase.
    at.secrets["app"] = {}
    at.run()
    return at


@pytest.mark.parametrize("page", ["jobs", "profile", "companies", "activity"])
def test_pages_render(app, monkeypatch, page):
    monkeypatch.setenv("DASHBOARD_START_PAGE", page)
    at = open_app()
    assert not at.exception, at.exception


def test_profile_page_with_data(app, monkeypatch):
    """With a pushed profile, the Profile page shows the answer bank and flags blanks."""
    from jobagent.config import MASTER_RESUME_PATH, PROFILE_PATH
    from jobagent.db import get_store
    from jobagent.profile_store import load_master_resume, load_profile

    if not PROFILE_PATH.exists() or not MASTER_RESUME_PATH.exists():
        pytest.skip("private files missing")
    profile = load_profile()
    profile.answers[0].value = None  # don't depend on the real file having blanks
    get_store().save_profile(profile.model_dump(mode="json"), load_master_resume().model_dump(mode="json"))
    monkeypatch.setenv("DASHBOARD_START_PAGE", "profile")
    at = open_app()
    assert not at.exception, at.exception
    assert any("answers are blank" in w.value for w in at.warning)
