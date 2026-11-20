from fastapi import HTTPException

from ..events import current_owner

# Tool 의 실패 코드를 HTTP 상태로 바꾼다. detail 에는 사용자에게 보여도 되는 문장만 들어 있다.
STATUS = {"BAD_ARGUMENT": 400, "NO_EPISODES": 400, "NO_RESULT": 404, "NOT_FOUND": 404,
          "AMBIGUOUS": 409, "NO_RUNTIME": 422, "NO_SUNRISE": 422, "UPSTREAM": 502}


def unwrap(result):
    if result["ok"]:
        return result["data"]
    raise HTTPException(STATUS.get(result["error"]["code"], 400), detail=result["error"])


def require_owner():
    """서버가 검증한 소유자만 통과한다. 미들웨어가 X-Owner-Token 을 확인해 current_owner 를 채운다."""
    owner = current_owner.get()
    if owner is None:
        raise HTTPException(401, detail={"code": "UNAUTHORIZED", "message": "세션을 확인할 수 없습니다. 페이지를 새로고침해 주세요."})
    return owner
