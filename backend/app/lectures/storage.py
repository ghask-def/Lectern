"""Lectures live in the Supabase `lectures` table (see supabase/lectures.sql). The full lecture is
kept as JSON in `data`; the other columns are what the past-lectures list needs."""

from datetime import UTC, datetime
from functools import cache

from supabase import Client, create_client

from app import config
from app.lectures.schemas import LectureSummary, StoredLecture

TABLE = "lectures"
SUMMARY_COLUMNS = "id, topic, title, total_minutes, module_count, modules_ready, created_at"


@cache
def _client() -> Client:
    if not config.SUPABASE_SERVICE_ROLE_KEY:
        raise RuntimeError("Set SUPABASE_SERVICE_ROLE_KEY in backend/.env to store lectures.")
    return create_client(config.SUPABASE_URL, config.SUPABASE_SERVICE_ROLE_KEY)


def save(lecture: StoredLecture) -> None:
    _client().table(TABLE).upsert({
        "id": lecture.id,
        "user_id": lecture.user_id,
        "topic": lecture.topic,
        "title": lecture.plan.title,
        "total_minutes": lecture.plan.total_minutes,
        "module_count": len(lecture.plan.modules),
        "modules_ready": len(lecture.modules),
        "created_at": lecture.created_at.isoformat(),
        "updated_at": datetime.now(UTC).isoformat(),
        "data": lecture.model_dump(mode="json"),
    }).execute()


def load(lecture_id: str) -> StoredLecture | None:
    response = _client().table(TABLE).select("data").eq("id", lecture_id).limit(1).execute()
    if not response.data:
        return None
    return StoredLecture.model_validate(response.data[0]["data"])


def list_for_user(user_id: str, limit: int = 50) -> list[LectureSummary]:
    response = (
        _client().table(TABLE).select(SUMMARY_COLUMNS)
        .eq("user_id", user_id).order("created_at", desc=True).limit(limit).execute()
    )
    return [LectureSummary.model_validate(row) for row in response.data]
