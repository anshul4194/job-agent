"""Send messages to your Telegram chat.

Setup: docs/SETUP.md, step 4. Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env.
Failures are swallowed and reported as False: a Telegram outage must never stop an agent.
"""

from __future__ import annotations

import logging

import httpx

from jobagent.config import get_settings

log = logging.getLogger(__name__)


def send(text: str) -> bool:
    s = get_settings()
    if not s.telegram_ready:
        log.info("Telegram not configured; message not sent: %s", text)
        return False
    try:
        r = httpx.post(
            f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage",
            json={"chat_id": s.telegram_chat_id, "text": text, "disable_web_page_preview": True},
            timeout=15,
        )
        r.raise_for_status()
        return True
    except httpx.HTTPError as e:
        log.warning("Telegram send failed: %s", e)
        return False


def get_updates(offset: int | None = None) -> list[dict]:
    """New messages to the bot (short poll). Empty when Telegram isn't configured or is down."""
    s = get_settings()
    if not s.telegram_ready:
        return []
    params: dict = {"timeout": 0, "allowed_updates": '["message"]'}
    if offset is not None:
        params["offset"] = offset
    try:
        r = httpx.get(
            f"https://api.telegram.org/bot{s.telegram_bot_token}/getUpdates", params=params, timeout=15
        )
        r.raise_for_status()
        return r.json().get("result", [])
    except httpx.HTTPError as e:
        log.warning("Telegram getUpdates failed: %s", e)
        return []
