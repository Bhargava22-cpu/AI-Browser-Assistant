"""Reserve drafts atomically; invoke Google APIs only after explicit approval."""
import asyncio
import json
from datetime import datetime, timezone

from app.agent.runner import settle_task
from app.config import settings
from app.services.email_assistant import compose_email, send_email, EmailDraftPlan
from app.services.calendar_assistant import create_event, EventPlan
from app.storage import database as db
from app.storage.models import EmailDraft, CalendarEventDraft

MODELS = {"email": EmailDraft, "calendar": CalendarEventDraft}
GETTERS = {"email": db.get_email_draft, "calendar": db.get_calendar_draft}
UPDATERS = {"email": db.update_email_draft_status, "calendar": db.update_calendar_draft_status}


async def resolve(module, draft_id, action):
    get, update = GETTERS[module], UPDATERS[module]
    draft = await get(draft_id)
    if draft is None:
        return None
    if draft.status != "pending_confirmation":
        return draft
    if action != "discard" and settings.mode == "extension":
        token_name = "token.json" if module == "email" else "token_calendar.json"
        if not (settings.credentials_dir / token_name).is_file():
            raise ValueError("Connect this Google service in the extension's Connection tab before approving")
    if not await db.claim_draft(MODELS[module], draft_id, "processing"):
        return await get(draft_id)
    try:
        if action == "discard":
            updated = await update(draft_id, "discarded")
        else:
            if module == "email":
                plan = EmailDraftPlan(draft.to_email, draft.subject, draft.body)
                result = await asyncio.to_thread(send_email, plan)
                extra = {"sent_at": datetime.now(timezone.utc)} if result.success else {}
                status = "sent"
            else:
                plan = EventPlan(draft.title, draft.start, draft.end, draft.timezone, draft.recurrence,
                                 json.loads(draft.attendees), draft.description)
                result = await asyncio.to_thread(create_event, plan)
                extra = {"event_id": result.event_id, "html_link": result.html_link,
                         "confirmed_at": datetime.now(timezone.utc)} if result.success else {}
                status = "created"
            updated = await update(draft_id, status if result.success else "failed", error=result.error, **extra)
    except Exception as exc:
        # Never automatically repeat a possibly successful external write.
        updated = await update(draft_id, "failed", error=f"Action failed or outcome is unknown: {exc}. Check the external service before retrying.")
    await db.add_event(draft.task_id, "approval_resolved", updated.status, module=module, draft_id=draft_id)
    await settle_task(draft.task_id)
    return updated


async def revise_email(draft_id, feedback):
    if not feedback.strip():
        raise ValueError("Provide revision feedback")
    draft = await db.get_email_draft(draft_id)
    if draft is None:
        return None
    if not await db.claim_draft(EmailDraft, draft_id, "revising"):
        return await db.get_email_draft(draft_id)
    try:
        row = await db.get_user_profile()
        if row is None:
            raise ValueError("Save your profile first")
        revised = await compose_email(row.model_dump(), draft.to_email, "", feedback=feedback,
                                      revise_from=EmailDraftPlan(draft.to_email, draft.subject, draft.body))
        await db.update_email_draft_content(draft_id, revised.subject, revised.body)
        await db.add_event(draft.task_id, "step", "Email draft revised", source="email")
    finally:
        await db.update_email_draft_status(draft_id, "pending_confirmation")
    return await db.get_email_draft(draft_id)
