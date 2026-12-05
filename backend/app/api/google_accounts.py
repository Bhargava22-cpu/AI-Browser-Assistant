"""Hosted OAuth consent; no browser or localhost callback on the server."""
import asyncio
import os
import time
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from google_auth_oauthlib.flow import Flow

from app.config import settings

router = APIRouter(prefix="/auth/google")
SCOPES = {"email": ["https://www.googleapis.com/auth/gmail.send"],
          "calendar": ["https://www.googleapis.com/auth/calendar.events"]}
FILES = {"email": "token.json", "calendar": "token_calendar.json"}
_states = {}


@router.get("/status")
async def status():
    return {name: (settings.credentials_dir / path).is_file() for name, path in FILES.items()}


@router.post("/{service}/start")
async def start(service: str):
    if service not in SCOPES:
        raise HTTPException(404, "Unknown Google connection")
    client_id, secret = os.getenv("GOOGLE_CLIENT_ID"), os.getenv("GOOGLE_CLIENT_SECRET")
    base = settings.public_base_url
    if not client_id or not secret or urlparse(base).scheme != "https":
        raise HTTPException(503, "Configure GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and HTTPS PUBLIC_BASE_URL on the backend")
    now = time.monotonic()
    for key, (_, _, expires) in list(_states.items()):
        if expires < now:
            _states.pop(key, None)
    if len(_states) >= 10:
        raise HTTPException(429, "Finish a pending Google connection first")
    redirect_uri = f"{base}/auth/google/callback"
    flow = Flow.from_client_config({"web": {
        "client_id": client_id, "client_secret": secret,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth", "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": [redirect_uri],
    }}, scopes=SCOPES[service], redirect_uri=redirect_uri, autogenerate_code_verifier=True)
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    _states[state] = (service, flow, now + 600)
    return {"url": url}


@router.get("/callback", response_class=HTMLResponse)
async def callback(state: str = "", code: str = "", error: str = ""):
    service, flow, expires = _states.pop(state, (None, None, 0))
    if not flow or expires < time.monotonic():
        raise HTTPException(400, "Google connection expired. Start again from the extension.")
    if error or not code:
        raise HTTPException(400, "Google connection was cancelled")
    try:
        await asyncio.to_thread(flow.fetch_token, code=code)
        settings.credentials_dir.mkdir(parents=True, exist_ok=True)
        path = settings.credentials_dir / FILES[service]
        temporary = path.with_suffix(".tmp")
        temporary.write_text(flow.credentials.to_json())
        temporary.chmod(0o600)
        temporary.replace(path)
        from app.services.email_assistant import gmail_client
        from app.services.calendar_assistant import calendar_client
        if service == "email":
            gmail_client._service = None
        else:
            calendar_client._service = None
    except Exception as exc:
        raise HTTPException(502, "Could not complete Google connection. Try again from the extension.") from exc
    return "<html><head><title>Account connected</title></head><body><h1>Google account connected</h1><p>Close this tab and return to the Browser Assistant extension.</p></body></html>"
