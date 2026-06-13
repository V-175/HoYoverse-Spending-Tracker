"""Gmail OAuth + receipt-email fetcher.

Heavy dependencies (google-api-python-client, BeautifulSoup) are imported
lazily inside functions so that the rest of the project — parser, analytics,
spreadsheet, PDF, sample mode — can run without them installed.
"""

from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Iterator

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
GMAIL_QUERY = 'from:no-reply@email.hoyoverse.com subject:"Receipt from HoYoverse"'


def authenticate(
    credentials_path: str | Path = "credentials.json",
    token_path: str | Path = "token.json",
):
    """Return authorized google Credentials, running the OAuth dance if needed."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds = None
    token_p = Path(token_path)
    if token_p.exists():
        creds = Credentials.from_authorized_user_file(str(token_p), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.info("Refreshing expired Gmail token")
            creds.refresh(Request())
        else:
            cred_p = Path(credentials_path)
            if not cred_p.exists():
                raise FileNotFoundError(
                    f"Missing {cred_p}. Download an OAuth client (Desktop App) "
                    f"from Google Cloud Console and save it as 'credentials.json'."
                )
            log.info("Starting OAuth consent flow (browser will open)")
            flow = InstalledAppFlow.from_client_secrets_file(str(cred_p), SCOPES)
            creds = flow.run_local_server(port=0)
        token_p.write_text(creds.to_json(), encoding="utf-8")
        log.info("Saved token to %s", token_p)

    return creds


def build_service(creds):
    from googleapiclient.discovery import build
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def list_message_ids(service) -> Iterator[str]:
    """Yield every message id matching the receipt query, paginated to the end."""
    page_token: str | None = None
    while True:
        resp = service.users().messages().list(
            userId="me", q=GMAIL_QUERY, pageToken=page_token, maxResults=500,
        ).execute()
        for m in resp.get("messages", []):
            yield m["id"]
        page_token = resp.get("nextPageToken")
        if not page_token:
            return


def get_message(service, message_id: str) -> dict:
    return service.users().messages().get(
        userId="me", id=message_id, format="full",
    ).execute()


def extract_body(message: dict) -> str:
    """Walk the MIME tree and return the best plaintext body we can find.

    Prefers text/plain. Falls back to text/html stripped via BeautifulSoup.
    Returns an empty string if nothing usable is present.
    """
    from bs4 import BeautifulSoup

    plain_parts: list[str] = []
    html_parts: list[str] = []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        body = part.get("body") or {}
        data = body.get("data")
        if data:
            try:
                decoded = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
            except (ValueError, UnicodeDecodeError) as exc:
                log.warning("Failed to decode MIME part (%s): %s", mime, exc)
                decoded = ""
            if mime == "text/plain":
                plain_parts.append(decoded)
            elif mime == "text/html":
                html_parts.append(decoded)
        for child in part.get("parts", []) or []:
            walk(child)

    walk(message.get("payload", {}) or {})

    if plain_parts:
        return "\n".join(plain_parts)
    if html_parts:
        soup = BeautifulSoup("\n".join(html_parts), "html.parser")
        # Convert <br> and block elements to newlines so labels stay on their own lines.
        for br in soup.find_all(["br"]):
            br.replace_with("\n")
        text = soup.get_text(separator="\n")
        # Collapse runs of blank lines.
        lines = [ln.rstrip() for ln in text.splitlines()]
        return "\n".join(ln for ln in lines if ln.strip())
    return ""
