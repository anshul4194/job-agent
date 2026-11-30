"""Language-model calls. Every call asks for JSON and validates it with a pydantic model.

    gemini_json(prompt, MyModel, system=...)  -> MyModel     (Gemini Flash, bulk work)

Claude (writing, phase 3) will be added here too. Agents call these through a
module-level function so tests can monkeypatch them; no test ever hits the network.

Gemini's free tier allows roughly 10 to 15 requests a minute, so calls are spaced
MIN_INTERVAL seconds apart and a 429 waits and retries.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time

import httpx
from pydantic import BaseModel, ValidationError

from jobagent.config import get_settings

log = logging.getLogger(__name__)


GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MIN_INTERVAL = 4.5  # seconds between Gemini calls (about 13 a minute)
MAX_RETRIES = 4

_lock = threading.Lock()
_last_call = 0.0
MAIN_COOLDOWN = 15 * 60  # after the main model fails, use the fallback this long (seconds)
_main_down_until = 0.0


class LLMError(RuntimeError):
    """The model could not be reached or kept returning invalid JSON."""


def _pace() -> None:
    global _last_call
    with _lock:
        wait = MIN_INTERVAL - (time.monotonic() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def _retry_delay(resp: httpx.Response, attempt: int) -> float:
    """Gemini puts a suggested delay like "retryDelay": "17s" in its 429 body."""
    m = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', resp.text)
    return float(m.group(1)) + 1 if m else 10.0 * (attempt + 1)


def _fallback(model: str, problem: str) -> str:
    """Switch to the lighter model once the main one is overloaded, timing out or out of quota."""
    global _main_down_until
    fb = get_settings().gemini_fallback_model
    if fb and model != fb:
        _main_down_until = time.monotonic() + MAIN_COOLDOWN
        log.warning("Gemini %s; using %s for this call", problem, fb)
        return fb
    return model


def _strip_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return text


def gemini_json[T: BaseModel](
    prompt: str, model_cls: type[T], system: str | None = None, temperature: float = 0.1
) -> T:
    """Ask Gemini for JSON matching `model_cls`. Retries rate limits and one bad answer."""
    s = get_settings()
    if not s.gemini_api_key:
        raise LLMError("GEMINI_API_KEY is not set in .env (docs/SETUP.md step 6).")
    body: dict = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}

    last_problem = ""
    model = s.gemini_model
    if time.monotonic() < _main_down_until and s.gemini_fallback_model:
        model = s.gemini_fallback_model  # main model failed recently; don't wait on it again
    for attempt in range(MAX_RETRIES):
        _pace()
        try:
            resp = httpx.post(
                GEMINI_URL.format(model=model),
                headers={"x-goog-api-key": s.gemini_api_key},
                json=body,
                timeout=60,
            )
        except httpx.HTTPError as e:
            last_problem = f"{model}: {type(e).__name__}"
            model = _fallback(model, last_problem)
            time.sleep(3 * (attempt + 1))
            continue
        if resp.status_code in (429, 500, 502, 503, 504):
            last_problem = f"{model}: HTTP {resp.status_code}"
            delay = _retry_delay(resp, attempt)
            new_model = _fallback(model, last_problem)
            if new_model != model:
                model, delay = new_model, 2.0  # a different model has its own capacity and quota
            log.info("Gemini %s, waiting %.0fs", last_problem, delay)
            time.sleep(delay)
            continue
        if resp.status_code != 200:
            raise LLMError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")
        text = ""
        try:
            parts = resp.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
            return model_cls.model_validate(json.loads(_strip_fences(text)))
        except (KeyError, IndexError, json.JSONDecodeError, ValidationError) as e:
            last_problem = f"bad JSON: {str(e)[:300]}"
            log.info("Gemini returned unusable JSON (%s); retrying", type(e).__name__)
            if text:
                body["contents"] += [
                    {"role": "model", "parts": [{"text": text}]},
                    {
                        "role": "user",
                        "parts": [
                            {
                                "text": f"That was invalid ({last_problem}). "
                                "Reply with only valid JSON in the asked shape."
                            }
                        ],
                    },
                ]
    raise LLMError(f"Gemini failed after {MAX_RETRIES} tries ({last_problem}).")
