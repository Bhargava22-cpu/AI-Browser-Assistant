import json
from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, model_validator



class CommandRequest(BaseModel):
    command: str = Field(min_length=1, max_length=10000)
    client_id: Optional[UUID] = None


class CommandResponse(BaseModel):
    task_id: str
    status: str
    message: str = Field(min_length=1, max_length=10000)


class AddressModel(BaseModel):
    street: str
    city: str
    state: str
    pincode: str
    country: str


class UserProfileRequest(BaseModel):
    name: str
    email: str
    phone: str
    address: AddressModel
    college: str
    degree: str
    graduation_year: int
    skills: list[str]
    resume_path: str
    linkedin: str
    github: str


class UserProfileResponse(UserProfileRequest):

    @model_validator(mode="before")
    @classmethod
    def parse_json_fields(cls, data):
        if isinstance(data, dict):
            if isinstance(data.get("address"), str):
                data["address"] = json.loads(data["address"])
            if isinstance(data.get("skills"), str):
                data["skills"] = json.loads(data["skills"])
        return data


class LearnedFieldsRequest(BaseModel):
    # normalized_label -> answer, e.g. {"how did you hear about us?": "Referred by a friend"}
    answers: dict[str, str]


class LearnedFieldsResponse(BaseModel):
    learned_fields: dict[str, str]


class EmailDraftResponse(BaseModel):
    draft_id: str
    task_id: str
    to_email: str
    subject: str
    body: str
    status: str
    error: Optional[str]
    created_at: datetime
    sent_at: Optional[datetime]


class EmailDraftReviseRequest(BaseModel):
    feedback: str = Field(min_length=1, max_length=10000)


class CalendarEventDraftResponse(BaseModel):
    draft_id: str
    task_id: str
    title: str
    start: str
    end: str
    timezone: str
    recurrence: Optional[str]
    attendees: list[str]
    description: str
    status: str
    error: Optional[str]
    event_id: Optional[str]
    html_link: Optional[str]
    created_at: datetime
    confirmed_at: Optional[datetime]

    @model_validator(mode="before")
    @classmethod
    def parse_attendees(cls, data):
        if isinstance(data, dict) and isinstance(data.get("attendees"), str):
            data["attendees"] = json.loads(data["attendees"])
        return data


class TaskReplyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=10000)
