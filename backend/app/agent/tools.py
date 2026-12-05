"""Tools prepare actions; external writes exist only in the approval service."""
import asyncio
import json

from langchain_core.tools import tool

from app.services.browser import get_worker, validate_url
from app.services.calendar_assistant import parse_schedule_intent
from app.services.email_assistant import compose_email
from app.services.form_filling import fill_form, describe_missing_field
from app.storage import database as db
from app.services import browser_bridge, extension_forms


def build_tools(runtime):
    @tool
    async def navigate_page(url: str) -> str:
        """Open an HTTP(S) webpage. Does not click buttons or submit forms."""
        validate_url(url)
        if runtime.client_id:
            result = await browser_bridge.request(runtime.task_id, runtime.client_id, "navigate_page", {"url": url})
            await runtime.emit("step", f"Opened {result.get('url', url)} in your selected tab", source="browser")
            return json.dumps(result)

        def navigate(page):
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
            return {"url": page.url, "title": page.title()}

        result = await asyncio.to_thread(get_worker().run, navigate)
        await runtime.emit("step", f"Opened {result['url']}", source="browser")
        return json.dumps(result)

    @tool
    async def read_page() -> str:
        """Read actual visible text from the current webpage; long pages are truncated."""
        if runtime.client_id:
            result = await browser_bridge.request(runtime.task_id, runtime.client_id, "read_page")
            await runtime.emit("step", f"Read {result.get('url', 'selected tab')}", source="browser")
            return json.dumps(result)
        result = await asyncio.to_thread(
            get_worker().run,
            lambda page: {"url": page.url, "text": page.inner_text("body")[:16000]},
        )
        await runtime.emit("step", f"Read {result['url']}", source="browser")
        return json.dumps(result)

    @tool
    async def fill_profile_form(target_url: str = "") -> str:
        """Fill a form from the saved profile. Leave URL empty to use the current page.
        Never submits. Missing fields pause the workflow for the user's answer.
        """
        if target_url:
            validate_url(target_url)
        profile = await runtime.profile()
        if runtime.client_id:
            return json.dumps(await extension_forms.fill(runtime, profile, target_url))
        result = await asyncio.to_thread(fill_form, get_worker(), profile, runtime.task_id, target_url or None)
        outcomes = [{"label": o.field.label or o.field.selector, "success": o.success, "error": o.error} for o in result.filled_fields]
        failed = any(not o.success for o in result.filled_fields) or bool(result.upload and result.upload.attempted and not result.upload.success)
        await runtime.emit("form_result", "Form filled; review and submit manually in the browser.",
                           fields=outcomes, warnings=result.warnings,
                           upload=vars(result.upload) if result.upload else None,
                           preview_url=f"/tasks/{runtime.task_id}/preview" if result.preview.screenshot_path else None)
        if result.missing_fields:
            runtime.missing_fields = result.missing_fields
            runtime.question = "Please provide: " + ", ".join(describe_missing_field(f) for f in result.missing_fields)
            await runtime.emit("input_required", runtime.question)
        if failed:
            raise ValueError("Some form fields or the resume upload failed. Review the field results before retrying.")
        return json.dumps({"filled": outcomes, "missing": [describe_missing_field(f) for f in result.missing_fields], "submitted": False})

    @tool
    async def draft_email(recipient: str, body_intent: str, subject_hint: str = "") -> str:
        """Prepare an email to a full literal email address. Never sends it."""
        plan = await compose_email(await runtime.profile(), recipient, body_intent, subject_hint or None)
        draft = await db.create_email_draft(runtime.task_id, plan.to_email, plan.subject, plan.body)
        await runtime.emit("draft_ready", "Email ready for review", module="email", draft_id=draft.draft_id)
        return f"Email draft {draft.draft_id} saved; NOT sent. Continue other independent requested actions."

    @tool
    async def draft_calendar_event(schedule_request: str) -> str:
        """Prepare an event from a natural-language request, including recurrence. Never creates it."""
        plan = await parse_schedule_intent(schedule_request)
        draft = await db.create_calendar_draft(runtime.task_id, plan.title, plan.start, plan.end,
                                               plan.timezone, plan.recurrence, plan.attendees, plan.description)
        await runtime.emit("draft_ready", "Calendar event ready for review", module="calendar", draft_id=draft.draft_id)
        return f"Calendar draft {draft.draft_id} saved; NOT created. Continue other independent requested actions."

    @tool
    async def ask_user(question: str) -> str:
        """Pause and ask for missing information or confirmation of a manual action."""
        runtime.question = question
        await runtime.emit("input_required", question)
        return "Paused. Wait for the user's reply before continuing."

    return [navigate_page, read_page, fill_profile_form, draft_email, draft_calendar_event, ask_user]
