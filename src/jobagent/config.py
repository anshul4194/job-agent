"""Settings and well-known paths.

Values come from environment variables or the `.env` file at the repo root
(see `.env.example`). Nothing secret is ever hard-coded or committed.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]
PRIVATE_DIR = ROOT / "private"  # git-ignored: your profile and resume
OUTPUT_DIR = ROOT / "output"  # git-ignored: generated PDFs, screenshots
LOG_DIR = ROOT / "logs"  # git-ignored: worker.log
CONFIG_DIR = ROOT / "config"  # committed: non-personal config such as company tiers

PROFILE_PATH = PRIVATE_DIR / "profile.yaml"
MASTER_RESUME_PATH = PRIVATE_DIR / "resume" / "master.yaml"
ORIGINAL_RESUME_PDF = PRIVATE_DIR / "resume" / "original.pdf"
COMPANIES_PATH = CONFIG_DIR / "companies.yaml"
BROWSER_PROFILE_DIR = ROOT / "browser-profile"  # git-ignored: the agents' own Chrome sign-ins
STATE_DIR = LOG_DIR / "state"  # git-ignored: small local state (LinkedIn budget, Telegram offset)
GMAIL_CLIENT_PATH = PRIVATE_DIR / "gmail_client.json"  # OAuth "Desktop app" client from Google Cloud
GMAIL_TOKEN_PATH = PRIVATE_DIR / "gmail_token.json"  # written by `jobagent gmail auth`

STORAGE_BUCKET = "documents"  # Supabase Storage bucket for PDFs and screenshots


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    supabase_url: str | None = None
    supabase_key: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    gemini_api_key: str | None = None
    anthropic_api_key: str | None = None
    gemini_model: str = "gemini-flash-latest"
    # Used for the remaining tries when the main model is overloaded (503) or times out.
    gemini_fallback_model: str = "gemini-flash-lite-latest"
    # Google Safe Browsing (Google Cloud API key with "Safe Browsing API" enabled).
    # Falls back to GEMINI_API_KEY, which works if that key's project has the API enabled.
    safe_browsing_api_key: str | None = None
    worker_name: str = "laptop"
    poll_seconds: float = 5.0
    # Browser: headed by default, LinkedIn is quicker to flag headless Chrome.
    browser_headless: bool = False
    browser_channel: str = "chrome"  # "chrome" = your installed Chrome; "" = Playwright's Chromium
    browser_offscreen: bool = False  # open the agents' window off-screen so it doesn't cover your work
    dashboard_url: str | None = None  # added to the Telegram digest, e.g. https://<app>.streamlit.app
    scan_hour_ist: int = 8  # the daily scan is queued at this hour (IST), or on the first poll after it

    @property
    def safe_browsing_key(self) -> str | None:
        return self.safe_browsing_api_key or self.gemini_api_key

    @property
    def supabase_ready(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)

    @property
    def telegram_ready(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)


@lru_cache
def get_settings() -> Settings:
    return Settings()
