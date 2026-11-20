"""Commander Console API. Raid 판정 API(/api/raid/*)와 독립이라, 여기가 실패해도 Raid 기능은 영향이 없다.

POST 는 실행을 시작하고 run_id 만 돌려준다. 진행 상황은 GET /runs/{id} 로 읽는다 (실제 단계 상태).
모든 경로는 서버가 검증한 소유자의 세션만 다룬다. 남의 run 은 '없는 것'(404)으로 보인다.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..agent.runs import RunBusy
from ..agent.schemas import MAX_MESSAGE_LEN
from ..events import current_session
from .common import require_owner

NOT_FOUND = {"code": "NOT_FOUND", "message": "찾을 수 없는 실행입니다."}


class ChatIn(BaseModel):
    message: str = Field(max_length=MAX_MESSAGE_LEN * 2)

    @field_validator("message")
    @classmethod
    def not_blank(cls, value):
        value = value.strip()
        if not value or len(value) > MAX_MESSAGE_LEN:
            raise ValueError(f"메시지는 1~{MAX_MESSAGE_LEN}자여야 합니다.")
        return value


def make_router(runs, memory, agent):
    router = APIRouter(prefix="/api/chat", tags=["chat"])

    @router.post("", status_code=202)
    def send(body: ChatIn):
        owner, session = require_owner(), current_session.get()
        try:
            run = runs.start(owner, session, body.message)
        except RunBusy as exc:
            busy = exc.code == "RUN_IN_PROGRESS"
            raise HTTPException(409 if busy else 503, detail={"code": exc.code, "message": "이전 요청을 처리 중이에요. 끝난 뒤 다시 보내 주세요." if busy else "지금 요청이 많아요. 잠시 후 다시 시도해 주세요."})
        return {"run_id": run.id, "status": run.status}

    @router.get("/runs/{run_id}")
    def get_run(run_id: str):
        snapshot = runs.get(run_id, require_owner())
        if snapshot is None:
            raise HTTPException(404, detail=NOT_FOUND)
        return snapshot

    @router.delete("/runs/{run_id}")
    def cancel(run_id: str):
        outcome = runs.cancel(run_id, require_owner())
        if outcome is None:
            raise HTTPException(404, detail=NOT_FOUND)
        return {"cancelled": outcome}  # False 이면 이미 끝난 실행이다

    @router.get("/history")
    def history():
        owner, session = require_owner(), current_session.get()
        state = memory.get(owner, session)
        return {"messages": state["messages"], "active_run": runs.active(owner, session), "context": state["conditions"]}  # context: 이어서 대화할 때 쓰이는 확정 조건

    @router.delete("/history")
    def clear():
        owner, session = require_owner(), current_session.get()
        if runs.active(owner, session):
            raise HTTPException(409, detail={"code": "RUN_IN_PROGRESS", "message": "처리 중인 요청이 끝난 뒤 지울 수 있어요."})
        return {"cleared": memory.reset(owner, session)}

    @router.get("/graph")
    def graph():
        require_owner()
        return {"steps": ["analyze", "plan", "execute", "judge", "respond"], "mermaid": agent.mermaid()}

    return router
