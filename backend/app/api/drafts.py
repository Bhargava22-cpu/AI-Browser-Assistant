from fastapi import APIRouter, HTTPException
from app.storage import database
from app.services import approvals
from app.api.schemas import EmailDraftResponse, EmailDraftReviseRequest, CalendarEventDraftResponse

router = APIRouter()

async def resolve_action(module, draft_id, action):
    try:
        return await approvals.resolve(module, draft_id, action)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/email/drafts/{draft_id}", response_model=EmailDraftResponse)
async def get_email_draft(draft_id: str):
    draft = await database.get_email_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    return EmailDraftResponse.model_validate(draft.model_dump())


@router.post("/email/drafts/{draft_id}/send", response_model=EmailDraftResponse)
async def send_email_draft(draft_id: str):
    draft = await resolve_action("email", draft_id, "approve")
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return EmailDraftResponse.model_validate(draft.model_dump())


@router.post("/email/drafts/{draft_id}/discard", response_model=EmailDraftResponse)
async def discard_email_draft(draft_id: str):
    draft = await resolve_action("email", draft_id, "discard")
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return EmailDraftResponse.model_validate(draft.model_dump())


@router.post("/email/drafts/{draft_id}/revise", response_model=EmailDraftResponse)
async def revise_email_draft(draft_id: str, body: EmailDraftReviseRequest):
    try:
        draft = await approvals.revise_email(draft_id, body.feedback)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return EmailDraftResponse.model_validate(draft.model_dump())


@router.get("/calendar/drafts/{draft_id}", response_model=CalendarEventDraftResponse)
async def get_calendar_draft(draft_id: str):
    draft = await database.get_calendar_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="Draft not found")
    return CalendarEventDraftResponse.model_validate(draft.model_dump())


@router.post("/calendar/drafts/{draft_id}/confirm", response_model=CalendarEventDraftResponse)
async def confirm_calendar_draft(draft_id: str):
    draft = await resolve_action("calendar", draft_id, "approve")
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return CalendarEventDraftResponse.model_validate(draft.model_dump())


@router.post("/calendar/drafts/{draft_id}/discard", response_model=CalendarEventDraftResponse)
async def discard_calendar_draft(draft_id: str):
    draft = await resolve_action("calendar", draft_id, "discard")
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return CalendarEventDraftResponse.model_validate(draft.model_dump())
