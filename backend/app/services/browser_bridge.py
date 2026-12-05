"""Durable requests executed by the owner's extension, never on the server browser."""
import asyncio
import json

from sqlalchemy import update
from sqlmodel import select

from app.config import settings
from app.storage import database as db
from app.storage.models import BrowserAction, Task

ALLOWED_ACTIONS = {"navigate_page", "read_page", "inspect_form", "fill_fields"}


async def request(task_id, client_id, action, payload=None):
    if action not in ALLOWED_ACTIONS:
        raise ValueError("Unsupported browser action")
    async with db.get_session() as session:
        row = BrowserAction(task_id=task_id, client_id=client_id, action=action, payload=json.dumps(payload or {}))
        session.add(row)
        await session.flush()
        await session.refresh(row)
        action_id = row.id
    try:
        async with asyncio.timeout(settings.browser_action_timeout):
            while True:
                async with db.get_session() as session:
                    row = await session.get(BrowserAction, action_id)
                    if row.status == "completed":
                        return json.loads(row.result)
                    if row.status == "failed":
                        raise ValueError(row.error or "Browser action failed")
                await asyncio.sleep(0.2)
    except (TimeoutError, asyncio.CancelledError) as exc:
        async with db.get_session() as session:
            await session.execute(update(BrowserAction).where(BrowserAction.id == action_id,
                BrowserAction.status.in_(["pending", "processing"])).values(
                    status="failed", error="Browser disconnected or timed out. Keep the extension panel open."))
        if isinstance(exc, TimeoutError):
            raise ValueError("The extension did not respond. Keep its panel open on the selected tab and try again.") from exc
        raise


async def pending(client_id):
    async with db.get_session() as session:
        result = await session.execute(select(BrowserAction).join(Task, BrowserAction.task_id == Task.task_id)
            .where(BrowserAction.client_id == client_id, BrowserAction.status.in_(["pending", "processing"]),
                   Task.status.in_(["pending", "running"])))
        return list(result.scalars())


async def claim(action_id, client_id):
    async with db.get_session() as session:
        result = await session.execute(update(BrowserAction).where(BrowserAction.id == action_id,
            BrowserAction.client_id == client_id, BrowserAction.status == "pending").values(status="processing"))
        return result.rowcount == 1


async def finish(action_id, client_id, success, result, error=None):
    async with db.get_session() as session:
        row = await session.get(BrowserAction, action_id)
        if row is None or row.client_id != client_id:
            raise ValueError("Browser request not found for this extension session")
        if row.status in {"completed", "failed"}:
            return row.status
        if row.status != "processing":
            raise ValueError("Claim the request before returning its result")
        status = "completed" if success else "failed"
        updated = await session.execute(update(BrowserAction).where(BrowserAction.id == action_id,
            BrowserAction.client_id == client_id, BrowserAction.status == "processing").values(
                status=status, result=json.dumps(result), error=error))
        if updated.rowcount:
            return status
        await session.refresh(row)
        return row.status
