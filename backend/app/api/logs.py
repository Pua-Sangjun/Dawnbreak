"""Mission Log API (F3014). 목록·상세·삭제만 있고 수정(PUT/PATCH)은 일부러 만들지 않는다.

모든 요청은 서버가 검증한 소유자의 기록만 다룬다. 다른 소유자의 세션은 '없는 것'(404)으로 보인다 — 존재 여부도 알려주지 않는다.
"""

from fastapi import APIRouter, Depends, HTTPException

from .common import require_owner


def _not_found():
    return HTTPException(404, detail={"code": "NOT_FOUND", "message": "실행 로그가 없습니다."})


def make_router(agent):
    router = APIRouter(prefix="/api/logs", tags=["logs"])

    @router.get("")
    def list_sessions(owner: str = Depends(require_owner)):
        return agent.sessions(owner)

    @router.get("/{session_id}")
    def get_session(session_id: str, owner: str = Depends(require_owner)):
        events = agent.session(session_id, owner)
        if not events:
            raise _not_found()
        return {"session_id": session_id, "events": events}

    @router.delete("/{session_id}", status_code=204)
    def delete_session(session_id: str, owner: str = Depends(require_owner)):
        if not agent.delete(session_id, owner):
            raise _not_found()

    return router
