import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from livekit import api
from supabase_auth.types import User

from app import config
from app.auth.dependencies import current_user
from app.lectures import modules, planner, storage
from app.lectures.schemas import (
    GeneratedModule,
    LectureRequest,
    LectureResponse,
    LectureSessionResponse,
    LectureSummary,
    StoredLecture,
)
from app.llm import LLMError

router = APIRouter(prefix="/lectures", tags=["lectures"])


@router.post("")
def create_lecture(
    request: LectureRequest, user: User = Depends(current_user)
) -> LectureResponse:
    try:
        result = planner.plan_lecture(request.topic)
    except LLMError as error:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "planning_failed", "message": str(error)},
        )

    lecture = StoredLecture(
        id=str(uuid4()),
        user_id=user.id,
        topic=request.topic,
        created_at=datetime.now(UTC),
        draft_model=config.LECTURE_DRAFT_MODEL,
        structure_model=config.LECTURE_STRUCTURE_MODEL,
        draft=result.draft,
        plan=result.plan,
        timings=result.timings,
    )
    storage.save(lecture)
    return LectureResponse(id=lecture.id, plan=result.plan)


@router.get("")
def list_lectures(user: User = Depends(current_user)) -> list[LectureSummary]:
    return storage.list_for_user(user.id)


@router.get("/{lecture_id}")
def get_lecture(lecture_id: UUID, user: User = Depends(current_user)) -> LectureResponse:
    lecture = _owned_lecture(lecture_id, user)
    return LectureResponse(id=lecture.id, plan=lecture.plan)


def _owned_lecture(lecture_id: UUID, user: User) -> StoredLecture:
    lecture = storage.load(str(lecture_id))
    if lecture is None or lecture.user_id != user.id:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "lecture_not_found", "message": "That lecture doesn't exist."},
        )
    return lecture


@router.post("/{lecture_id}/session")
def create_session(lecture_id: UUID, user: User = Depends(current_user)) -> LectureSessionResponse:
    lecture = _owned_lecture(lecture_id, user)
    if not (config.LIVEKIT_URL and config.LIVEKIT_API_KEY and config.LIVEKIT_API_SECRET):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            {"code": "voice_unavailable", "message": "LiveKit isn't configured in backend/.env."},
        )

    room = f"lecture-{lecture.id}-{uuid4().hex[:8]}"
    token = (
        api.AccessToken(config.LIVEKIT_API_KEY, config.LIVEKIT_API_SECRET)
        .with_identity(f"learner-{user.id}")
        .with_name(user.email or "Learner")
        .with_ttl(timedelta(hours=2))
        .with_grants(api.VideoGrants(room_join=True, room=room))
        .with_room_config(api.RoomConfiguration(agents=[
            api.RoomAgentDispatch(agent_name="lecturer", metadata=json.dumps({"lecture_id": lecture.id})),
        ]))
        .to_jwt()
    )
    return LectureSessionResponse(url=config.LIVEKIT_URL, token=token, room=room)


@router.post("/{lecture_id}/modules")
def generate_modules(lecture_id: UUID, user: User = Depends(current_user)) -> list[GeneratedModule]:
    lecture = _owned_lecture(lecture_id, user)
    try:
        return modules.generate_modules(lecture, config.LECTURE_MODULE_LIMIT)
    except LLMError as error:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "generation_failed", "message": str(error)},
        )
