from fastapi import APIRouter, HTTPException
from app.storage import database
from app.api.schemas import UserProfileRequest, UserProfileResponse, LearnedFieldsRequest, LearnedFieldsResponse

router = APIRouter()

@router.get("/user/profile", response_model=UserProfileResponse)
async def get_profile():
    profile = await database.get_user_profile()
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")
    return UserProfileResponse.model_validate(profile.model_dump())


@router.post("/user/profile", response_model=UserProfileResponse)
async def update_profile(body: UserProfileRequest):
    profile = await database.upsert_user_profile(body.model_dump())
    return UserProfileResponse.model_validate(profile.model_dump())


@router.get("/user/learned-fields", response_model=LearnedFieldsResponse)
async def get_learned_fields():
    return LearnedFieldsResponse(learned_fields=await database.get_learned_fields())


@router.post("/user/learned-fields", response_model=LearnedFieldsResponse)
async def post_learned_fields(body: LearnedFieldsRequest):
    # Keys should be the exact field label as reported in a task's "needs manual input"
    # step (case/whitespace-insensitive) — form_filling.mapper.normalize_label
    # is the canonical normalizer applied on the matching side.
    try:
        learned = await database.save_learned_fields(body.answers)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return LearnedFieldsResponse(learned_fields=learned)
