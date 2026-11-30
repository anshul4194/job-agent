"""Gmail access. Phase 2 is read-only: the Scout reads job alert emails.

One-time sign-in: `uv run jobagent gmail auth` (opens a browser, saves
private/gmail_token.json). Phase 3 adds the compose scope for drafts and will
ask you to sign in again. No code here, or anywhere, sends email (hard rule 2).
"""

from __future__ import annotations

import base64
import html
import re
from typing import Any

from jobagent.config import GMAIL_CLIENT_PATH, GMAIL_TOKEN_PATH

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class GmailNotAuthorized(RuntimeError):
    pass


def authorize() -> None:
    """Run the browser sign-in and save the token. Used by `jobagent gmail auth`."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not GMAIL_CLIENT_PATH.exists():
        raise GmailNotAuthorized(f"{GMAIL_CLIENT_PATH} is missing (docs/SETUP.md step 6).")
    flow = InstalledAppFlow.from_client_secrets_file(str(GMAIL_CLIENT_PATH), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    GMAIL_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")


def service() -> Any:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    if not GMAIL_TOKEN_PATH.exists():
        raise GmailNotAuthorized("Gmail isn't signed in. Run `uv run jobagent gmail auth` once.")
    creds = Credentials.from_authorized_user_file(str(GMAIL_TOKEN_PATH), SCOPES)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as e:  # noqa: BLE001 - revoked or expired refresh token
                raise GmailNotAuthorized(
                    f"Gmail sign-in expired ({e}). Run `uv run jobagent gmail auth`."
                ) from e
            GMAIL_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise GmailNotAuthorized("Gmail sign-in is invalid. Run `uv run jobagent gmail auth`.")
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


# --------------------------------------------------------------------------- message helpers
def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _parts(payload: dict) -> list[dict]:
    out = [payload]
    for p in payload.get("parts", []) or []:
        out += _parts(p)
    return out


def html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d|table)>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", " ", markup))
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def message_content(msg: dict) -> tuple[str, str, str, list[str]]:
    """(subject, sender, text, links) from a `format=full` message."""
    headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
    plain, markup = "", ""
    for p in _parts(msg["payload"]):
        data = (p.get("body") or {}).get("data")
        if not data:
            continue
        if p.get("mimeType") == "text/plain" and not plain:
            plain = _decode(data)
        elif p.get("mimeType") == "text/html" and not markup:
            markup = _decode(data)
    links = [html.unescape(h) for h in re.findall(r'href="(https?://[^"]+)"', markup)]
    if not links:
        links = re.findall(r"https?://[^\s<>\")\]]+", plain)
    text = plain.strip() or html_to_text(markup)
    return headers.get("subject", ""), headers.get("from", ""), text, list(dict.fromkeys(links))
