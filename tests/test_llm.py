import httpx
import pytest
from pydantic import BaseModel

import jobagent.llm as llm
from jobagent.config import get_settings
from jobagent.llm import gemini_json as real_gemini_json  # captured before conftest stubs it


class Out(BaseModel):
    ok: bool


def reply(status: int, text: str = "") -> httpx.Response:
    body = {"candidates": [{"content": {"parts": [{"text": text}]}}]} if status == 200 else {"error": {}}
    return httpx.Response(status, json=body, request=httpx.Request("POST", "https://x"))


@pytest.fixture
def fake_gemini(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "gemini_api_key", "k")
    monkeypatch.setattr(s, "gemini_model", "main")
    monkeypatch.setattr(s, "gemini_fallback_model", "lite")
    monkeypatch.setattr(llm, "MIN_INTERVAL", 0)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setattr(llm, "_main_down_until", 0.0)
    calls: list[str] = []

    def install(responses):
        def post(url, headers, json, timeout):
            calls.append(url.split("/models/")[1].split(":")[0])
            assert headers["x-goog-api-key"] == "k" and "key=" not in url
            r = responses.pop(0)
            if isinstance(r, Exception):
                raise r
            return r

        monkeypatch.setattr(llm.httpx, "post", post)
        return calls

    return install


def test_falls_back_to_lite_model_when_overloaded(fake_gemini):
    calls = fake_gemini([reply(503), reply(200, '{"ok": true}')])
    assert real_gemini_json("hi", Out) == Out(ok=True)
    assert calls == ["main", "lite"]
    # the next call skips the overloaded main model for a while
    fake_gemini([reply(200, '{"ok": true}')])
    real_gemini_json("again", Out)
    assert calls[-1] == "lite"


def test_timeout_then_bad_json_then_good(fake_gemini):
    calls = fake_gemini(
        [httpx.ReadTimeout("slow"), reply(200, "not json"), reply(200, '```json\n{"ok": false}\n```')]
    )
    assert real_gemini_json("hi", Out) == Out(ok=False)
    assert calls == ["main", "lite", "lite"]


def test_gives_up_with_clear_error(fake_gemini):
    fake_gemini([reply(503)] * 4)
    with pytest.raises(llm.LLMError, match="after 4 tries"):
        real_gemini_json("hi", Out)
