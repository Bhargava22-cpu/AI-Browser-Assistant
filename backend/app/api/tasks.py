import asyncio
import json

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from app.agent.runner import manager, WorkflowBusy
from app.api.schemas import CommandRequest, CommandResponse, TaskReplyRequest
from app.config import settings
from app.auth import authorize_socket
from app.storage import database as db

router = APIRouter()


def event_payload(event):
    return {"id": event.id, "type": event.kind, "content": event.content,
            "data": json.loads(event.data), "created_at": event.created_at.isoformat()}


async def snapshot(task):
    return {"task_id": task.task_id, "command": task.command, "status": task.status,
            "browser_client_id": task.browser_client_id,
            "error": task.error, "created_at": task.created_at,
            "events": [event_payload(e) for e in await db.list_events(task.task_id)]}


@router.post("/command", response_model=CommandResponse)
async def command(body: CommandRequest):
    try:
        if settings.mode == "extension" and body.client_id is None:
            raise ValueError("Use the browser extension and select a tab before running commands")
        task = await manager.submit(body.command, str(body.client_id) if body.client_id else None)
    except WorkflowBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return CommandResponse(task_id=task.task_id, status="pending", message="Command queued")


@router.get("/tasks")
async def history(limit: int = Query(50, ge=1, le=200)):
    return [await snapshot(task) for task in await db.list_tasks(limit)]


@router.get("/status/{task_id}")
async def status(task_id: str):
    task = await db.get_task(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    return await snapshot(task)


@router.post("/tasks/{task_id}/reply")
async def reply(task_id: str, body: TaskReplyRequest):
    try:
        await manager.reply(task_id, body.message)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return await snapshot(await db.get_task(task_id))


@router.get("/tasks/{task_id}/preview")
async def preview(task_id: str):
    if not await db.get_task(task_id):
        raise HTTPException(404, "Task not found")
    # Derive the path from a validated database ID, never from a client-supplied path.
    path = settings.screenshots_dir / f"{task_id}.png"
    if not path.is_file():
        raise HTTPException(404, "No preview available")
    return FileResponse(path, media_type="image/png")


@router.post("/tasks/{task_id}/cancel")
async def cancel(task_id: str):
    try:
        await manager.cancel(task_id)
    except WorkflowBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return await snapshot(await db.get_task(task_id))


@router.websocket("/ws/{task_id}")
async def stream(websocket: WebSocket, task_id: str):
    if not await authorize_socket(websocket, task_id):
        return
    await websocket.accept()
    try:
        try:
            cursor = max(0, int(websocket.query_params.get("after", "0")))
        except ValueError:
            await websocket.close(code=1008, reason="Invalid event cursor")
            return
        previous_status = None
        while True:
            task = await db.get_task(task_id)
            if task is None:
                await websocket.send_json({"type": "error", "content": "Task not found"})
                await websocket.close()
                return
            # Each subscriber reads its own durable cursor; no shared consuming queue.
            for event in await db.list_events(task_id, cursor):
                await websocket.send_json(event_payload(event))
                cursor = event.id
            if task.status != previous_status:
                await websocket.send_json({"type": "status", "status": task.status, "error": task.error})
                previous_status = task.status
            if task.status not in {"pending", "running"}:
                await websocket.send_json({"type": "done", "status": task.status})
                await websocket.close()
                return
            await asyncio.sleep(0.2)
    except WebSocketDisconnect:
        return
