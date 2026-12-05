"""Async SQLite persistence. This application runs as one local process."""
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Optional

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlmodel import SQLModel, select

from app.config import settings
from app.storage.models import BrowserAction, CalendarEventDraft, EmailDraft, Task, TaskEvent, UserProfile
from app.services.form_filling.mapper import normalize_label

async_engine = create_async_engine(f"sqlite+aiosqlite:///{settings.database_path}", echo=False)
async_session_factory = sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
_write_lock = asyncio.Lock()


@asynccontextmanager
async def get_session():
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db():
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    async with async_engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
        columns = {row[1] for row in await conn.exec_driver_sql("PRAGMA table_info(userprofile)")}
        if columns and "learned_fields" not in columns:
            await conn.exec_driver_sql("ALTER TABLE userprofile ADD COLUMN learned_fields VARCHAR DEFAULT '{}'")
        columns = {row[1] for row in await conn.exec_driver_sql("PRAGMA table_info(task)")}
        if "browser_client_id" not in columns:
            await conn.exec_driver_sql("ALTER TABLE task ADD COLUMN browser_client_id VARCHAR")
    # Existing databases keep their task/profile/draft rows. Import old text logs once.
    async with get_session() as session:
        result = await session.execute(select(Task).where(Task.steps != "[]"))
        for task in result.scalars():
            existing = await session.execute(select(TaskEvent.id).where(TaskEvent.task_id == task.task_id).limit(1))
            if existing.first() is None:
                for step in json.loads(task.steps):
                    session.add(TaskEvent(task_id=task.task_id, kind="step", content=step))


async def recover_interrupted_tasks():
    async with get_session() as session:
        await session.execute(update(BrowserAction).where(BrowserAction.status.in_(["pending", "processing"]))
                              .values(status="failed", error="Backend restarted during browser action"))
        result = await session.execute(select(Task).where(Task.status.in_(["pending", "running", "awaiting_input"])))
        for task in result.scalars():
            task.status = "failed"
            task.error = "Server restarted during execution. Start a new command to continue."
            session.add(task)
        for model in (EmailDraft, CalendarEventDraft):
            result = await session.execute(select(model).where(model.status.in_(["processing", "revising"])))
            for draft in result.scalars():
                draft.status = "failed"
                draft.error = "Approval was interrupted. Check the external service before retrying."
                session.add(draft)
                task = await session.get(Task, draft.task_id)
                if task:
                    task.status, task.error = "failed", draft.error
                    session.add(task)


# ---------- Task CRUD ----------

async def create_task(command: str, client_id: str | None = None) -> Task:
    async with get_session() as session:
        task = Task(command=command, browser_client_id=client_id)
        session.add(task)
        await session.flush()
        await session.refresh(task)
        return task


async def get_task(task_id: str) -> Optional[Task]:
    async with get_session() as session:
        result = await session.execute(select(Task).where(Task.task_id == task_id))
        return result.scalar_one_or_none()


async def update_task_status(task_id: str, status: str, error: Optional[str] = None) -> None:
    async with get_session() as session:
        result = await session.execute(select(Task).where(Task.task_id == task_id))
        task = result.scalar_one_or_none()
        if task:
            task.status = status
            if error:
                task.error = error
            session.add(task)


async def list_tasks(limit: int = 50) -> list[Task]:
    async with get_session() as session:
        result = await session.execute(select(Task).order_by(Task.created_at.desc()).limit(limit))
        return list(result.scalars())


async def list_task_drafts(task_id: str) -> list:
    async with get_session() as session:
        drafts = []
        for model in (EmailDraft, CalendarEventDraft):
            result = await session.execute(select(model).where(model.task_id == task_id))
            drafts.extend(result.scalars())
        return drafts


async def claim_draft(model, draft_id: str, status: str) -> bool:
    async with get_session() as session:
        result = await session.execute(
            update(model).where(model.draft_id == draft_id, model.status == "pending_confirmation").values(status=status)
        )
        return result.rowcount == 1


async def add_event(task_id: str, kind: str, content: str = "", **data) -> TaskEvent:
    # Event rows avoid read/modify/write races on a JSON array of steps.
    async with _write_lock:
        async with get_session() as session:
            event = TaskEvent(task_id=task_id, kind=kind, content=content, data=json.dumps(data))
            session.add(event)
            await session.flush()
            await session.refresh(event)
            return event


async def list_events(task_id: str, after: int = 0) -> list[TaskEvent]:
    async with get_session() as session:
        result = await session.execute(select(TaskEvent).where(TaskEvent.task_id == task_id, TaskEvent.id > after).order_by(TaskEvent.id))
        return list(result.scalars())


# ---------- UserProfile CRUD ----------

async def get_user_profile() -> Optional[UserProfile]:
    async with get_session() as session:
        result = await session.execute(select(UserProfile).where(UserProfile.id == 1))
        return result.scalar_one_or_none()


async def upsert_user_profile(data: dict) -> UserProfile:
    address = data.get("address", {})
    skills = data.get("skills", [])

    async with get_session() as session:
        result = await session.execute(select(UserProfile).where(UserProfile.id == 1))
        profile = result.scalar_one_or_none()

        if profile is None:
            profile = UserProfile(id=1)

        profile.name = data.get("name", "")
        profile.email = data.get("email", "")
        profile.phone = data.get("phone", "")
        profile.address = json.dumps(address if isinstance(address, dict) else address.model_dump())
        profile.college = data.get("college", "")
        profile.degree = data.get("degree", "")
        profile.graduation_year = data.get("graduation_year", 0)
        profile.skills = json.dumps(skills)
        profile.resume_path = data.get("resume_path", "")
        profile.linkedin = data.get("linkedin", "")
        profile.github = data.get("github", "")

        session.add(profile)
        await session.flush()
        await session.refresh(profile)
        return profile


# ---------- Learned fields (answers to previously-missing form fields) ----------

async def get_learned_fields() -> dict:
    profile = await get_user_profile()
    if profile is None:
        return {}
    return json.loads(profile.learned_fields)


async def save_learned_fields(answers: dict) -> dict:
    async with get_session() as session:
        result = await session.execute(select(UserProfile).where(UserProfile.id == 1))
        profile = result.scalar_one_or_none()
        if profile is None:
            raise ValueError("No user profile found — cannot save learned fields")

        learned = json.loads(profile.learned_fields)
        learned.update({normalize_label(k): v for k, v in answers.items()})
        profile.learned_fields = json.dumps(learned)

        session.add(profile)
        await session.flush()
        await session.refresh(profile)
        return json.loads(profile.learned_fields)


# ---------- EmailDraft CRUD (Module 2 — draft/confirm/send flow) ----------

async def create_email_draft(task_id: str, to_email: str, subject: str, body: str) -> EmailDraft:
    async with get_session() as session:
        draft = EmailDraft(task_id=task_id, to_email=to_email, subject=subject, body=body)
        session.add(draft)
        await session.flush()
        await session.refresh(draft)
        return draft


async def get_email_draft(draft_id: str) -> Optional[EmailDraft]:
    async with get_session() as session:
        result = await session.execute(select(EmailDraft).where(EmailDraft.draft_id == draft_id))
        return result.scalar_one_or_none()


async def update_email_draft_status(
    draft_id: str,
    status: str,
    error: Optional[str] = None,
    sent_at: Optional[datetime] = None,
) -> Optional[EmailDraft]:
    async with get_session() as session:
        result = await session.execute(select(EmailDraft).where(EmailDraft.draft_id == draft_id))
        draft = result.scalar_one_or_none()
        if draft:
            draft.status = status
            if error is not None:
                draft.error = error
            if sent_at is not None:
                draft.sent_at = sent_at
            session.add(draft)
            await session.flush()
            await session.refresh(draft)
        return draft


async def update_email_draft_content(draft_id: str, subject: str, body: str) -> Optional[EmailDraft]:
    """Overwrites a still-pending draft's subject/body in place — used by the
    "suggest changes" revise flow, which re-composes the same draft rather than
    creating a new one."""
    async with get_session() as session:
        result = await session.execute(select(EmailDraft).where(EmailDraft.draft_id == draft_id))
        draft = result.scalar_one_or_none()
        if draft:
            draft.subject = subject
            draft.body = body
            session.add(draft)
            await session.flush()
            await session.refresh(draft)
        return draft


# ---------- CalendarEventDraft CRUD (Module 4 — draft/confirm/discard flow) ----------

async def create_calendar_draft(
    task_id: str,
    title: str,
    start: str,
    end: str,
    tz: str,
    recurrence: Optional[str],
    attendees: list[str],
    description: str,
) -> CalendarEventDraft:
    async with get_session() as session:
        draft = CalendarEventDraft(
            task_id=task_id,
            title=title,
            start=start,
            end=end,
            timezone=tz,
            recurrence=recurrence,
            attendees=json.dumps(attendees),
            description=description,
        )
        session.add(draft)
        await session.flush()
        await session.refresh(draft)
        return draft


async def get_calendar_draft(draft_id: str) -> Optional[CalendarEventDraft]:
    async with get_session() as session:
        result = await session.execute(
            select(CalendarEventDraft).where(CalendarEventDraft.draft_id == draft_id)
        )
        return result.scalar_one_or_none()


async def update_calendar_draft_status(
    draft_id: str,
    status: str,
    error: Optional[str] = None,
    event_id: Optional[str] = None,
    html_link: Optional[str] = None,
    confirmed_at: Optional[datetime] = None,
) -> Optional[CalendarEventDraft]:
    async with get_session() as session:
        result = await session.execute(
            select(CalendarEventDraft).where(CalendarEventDraft.draft_id == draft_id)
        )
        draft = result.scalar_one_or_none()
        if draft:
            draft.status = status
            if error is not None:
                draft.error = error
            if event_id is not None:
                draft.event_id = event_id
            if html_link is not None:
                draft.html_link = html_link
            if confirmed_at is not None:
                draft.confirmed_at = confirmed_at
            session.add(draft)
            await session.flush()
            await session.refresh(draft)
        return draft
