import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel


# ---------- SQLModel tables ----------

class Task(SQLModel, table=True):
    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    command: str
    status: str = Field(default="pending")  # pending/running, awaiting_input/confirmation, completed/failed/cancelled
    steps: str = Field(default="[]")        # Legacy text logs; new execution uses TaskEvent
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error: Optional[str] = Field(default=None)
    browser_client_id: Optional[str] = Field(default=None)


class UserProfile(SQLModel, table=True):
    id: int = Field(default=1, primary_key=True)  # single-row table
    name: str
    email: str
    phone: str
    address: str        # JSON string {"street", "city", "state", "pincode", "country"}
    college: str
    degree: str
    graduation_year: int
    skills: str         # JSON string list[str]
    resume_path: str
    linkedin: str
    github: str
    learned_fields: str = Field(default="{}")  # JSON string {normalized_label: answer}


class EmailDraft(SQLModel, table=True):
    draft_id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    task_id: str
    to_email: str
    subject: str
    body: str
    status: str = Field(default="pending_confirmation")  # pending_confirmation | sent | failed | discarded
    error: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    sent_at: Optional[datetime] = Field(default=None)


class CalendarEventDraft(SQLModel, table=True):
    draft_id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    task_id: str
    title: str
    start: str  # ISO 8601 datetime string
    end: str  # ISO 8601 datetime string
    timezone: str
    recurrence: Optional[str] = Field(default=None)  # RFC5545 RRULE
    attendees: str = Field(default="[]")  # JSON string list[str]
    description: str = Field(default="")
    status: str = Field(default="pending_confirmation")  # pending_confirmation | created | failed | discarded
    error: Optional[str] = Field(default=None)
    event_id: Optional[str] = Field(default=None)  # Google Calendar event id, once created
    html_link: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    confirmed_at: Optional[datetime] = Field(default=None)



class TaskEvent(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: str = Field(index=True)
    kind: str
    content: str = ""
    data: str = "{}"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BrowserAction(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    task_id: str = Field(index=True)
    client_id: str = Field(index=True)
    action: str
    payload: str
    status: str = "pending"
    result: str = "{}"
    error: Optional[str] = None
