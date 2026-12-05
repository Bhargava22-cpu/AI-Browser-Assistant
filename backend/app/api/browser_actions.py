from uuid import UUID
import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import browser_bridge

router = APIRouter(prefix="/browser")


class BrowserClient(BaseModel):
    client_id: UUID


class BrowserResult(BrowserClient):
    success: bool
    result: dict = Field(default_factory=dict)
    error: str | None = Field(default=None, max_length=2000)


@router.get("/{client_id}/requests")
async def pending(client_id: UUID):
    return [{"id": row.id, "task_id": row.task_id, "action": row.action,
             "status": row.status, "payload": json.loads(row.payload)}
            for row in await browser_bridge.pending(str(client_id))]


@router.post("/requests/{action_id}/claim")
async def claim(action_id: UUID, body: BrowserClient):
    return {"claimed": await browser_bridge.claim(str(action_id), str(body.client_id))}


@router.post("/requests/{action_id}/result")
async def result(action_id: UUID, body: BrowserResult):
    if len(json.dumps(body.result)) > 200000:
        raise HTTPException(413, "Browser result is too large")
    try:
        status = await browser_bridge.finish(str(action_id), str(body.client_id), body.success, body.result, body.error)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": status}
