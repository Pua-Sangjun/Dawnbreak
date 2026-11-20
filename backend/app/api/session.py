"""세션 발급. 클라이언트가 세션 id 를 정하지 않고 서버가 발급한다.

- 유효한 X-Owner-Token 이 있으면 그 소유자에게, 없거나 틀리면 새 소유자(와 토큰)를 만들어 준다.
- 이미 소유한 세션 id(X-Session-Id)가 오면 그 세션을 이어 쓰고(새로고침), 아니면 새 세션을 발급한다.
- 소유자 토큰은 새 소유자가 만들어질 때 응답에 한 번만 담긴다.
"""

from fastapi import APIRouter, Request, Response

from ..events import current_owner


def make_router(store):
    router = APIRouter(prefix="/api", tags=["session"])

    @router.post("/session")
    def issue_session(request: Request, response: Response):
        response.headers["Cache-Control"] = "no-store"
        owner = current_owner.get()  # 미들웨어가 토큰을 검증해 채운 값
        owner_token = None
        if owner is None:
            owner, owner_token = store.create_owner()
        claimed = request.headers.get("x-session-id", "")
        reused = store.owns(owner, claimed)
        session_id = claimed if reused else store.issue_session(owner)
        if reused:
            store.touch(session_id)
        return {"session_id": session_id, "owner_token": owner_token, "reused": reused}

    return router
