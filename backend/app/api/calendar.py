"""일정 API (F3023). Agent 의 일정 Tool 과 같은 Tool 을 부른다 (구현체가 로컬 저장소든 다른 것이든 응답 모양은 같다)."""

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from ..tools import run_tool
from .common import require_owner, unwrap

router = APIRouter(prefix="/api/calendar", tags=["calendar"], dependencies=[Depends(require_owner)])


class EventIn(BaseModel):
    raid_id: int  # 식별자 하나만 받는다. 제목과 시각은 서버가 Raid 에서 읽는다


@router.get("/busy")
def busy(date: str = Query(pattern=r"^\d{4}-\d{2}-\d{2}$"), tz: str = Query(default="UTC", max_length=64)):
    return unwrap(run_tool("get_free_busy", date=date, tz=tz))


@router.post("/events", status_code=201)
def create_event(body: EventIn):
    return unwrap(run_tool("create_calendar_event", raid_id=body.raid_id))
