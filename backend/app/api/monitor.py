"""System Monitor API. 집계 값만 돌려주고 개별 로그(세션 id 등)는 돌려주지 않는다."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query

from ..http_client import SOURCES
from ..monitor import hour_start, summarize
from .common import require_owner


def make_router(agent):
    router = APIRouter(prefix="/api/monitor", tags=["monitor"], dependencies=[Depends(require_owner)])

    @router.get("/summary")
    def summary(hours: int = Query(default=24, ge=1, le=168)):
        now = datetime.now(timezone.utc)
        since = (hour_start(now) - timedelta(hours=hours - 1)).isoformat(timespec="milliseconds")
        return summarize(agent.api_requests(since), agent.tool_events(since), now=now, hours=hours,
                         sources=sorted(set(SOURCES.values())), agent_events=agent.agent_event_count(since), agent_rows=agent.agent_events(since),
                         retention=agent.retention_info())

    return router
