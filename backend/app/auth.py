"""Single-owner API authentication and short-lived, single-use WebSocket tickets."""
import os
import secrets
import time

from fastapi import APIRouter, HTTPException, WebSocket
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

router = APIRouter()
_tickets = {}


def access_key():
    return os.getenv("AGENT_ACCESS_KEY", "")


def validate_hosted_settings():
    if settings.mode not in {"local", "extension"}:
        raise RuntimeError("AGENT_MODE must be local or extension")
    if settings.mode == "extension" and len(access_key()) < 32:
        raise RuntimeError("Hosted extension mode requires AGENT_ACCESS_KEY with at least 32 characters")


class OwnerAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path in {"/health", "/auth/google/callback"}:
            return await call_next(request)
        key = access_key()
        if settings.mode == "extension" and not key:
            return JSONResponse({"detail": "Backend authentication is not configured"}, status_code=503)
        if key and not secrets.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {key}".encode()):
            return JSONResponse({"detail": "Invalid backend access key"}, status_code=401)
        return await call_next(request)


class TicketRequest(BaseModel):
    task_id: str


@router.post("/auth/socket-ticket")
async def socket_ticket(body: TicketRequest):
    now = time.monotonic()
    for ticket, (_, expiry) in list(_tickets.items()):
        if expiry < now:
            _tickets.pop(ticket, None)
    if len(_tickets) >= 100:
        raise HTTPException(429, "Too many connections; wait a minute")
    token = secrets.token_urlsafe(32)
    _tickets[token] = (body.task_id, now + 60)
    return {"ticket": token}


async def authorize_socket(websocket: WebSocket, task_id: str):
    if not access_key() and settings.mode == "local":
        return True
    token = websocket.query_params.get("ticket", "")
    target, expires = _tickets.pop(token, (None, 0))
    if target != task_id or expires < time.monotonic():
        await websocket.close(code=1008, reason="Missing or expired connection ticket")
        return False
    return True
