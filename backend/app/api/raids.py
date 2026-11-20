"""Raid 관리 API (F3015, F3016): 저장, 목록·상세 조회, 수정, 삭제.

저장·수정 때 서버가 판정을 다시 계산해 스냅샷으로 저장한다 (클라이언트가 보낸 판정 값은 받지 않는다).
"""

from fastapi import APIRouter, Depends, HTTPException

from ..analysis import analyze
from ..events import bus
from ..schemas import RaidIn, RaidOut
from .common import require_owner, unwrap


def _fields(body):
    return {"title": body.title.strip(), "show_id": body.show_id, "area": body.area, "date": body.date,
            "start": body.start, "episodes": [e.model_dump() for e in body.episodes]}


def _not_found():
    return HTTPException(404, detail={"code": "NOT_FOUND", "message": "그 Raid 를 찾지 못했습니다."})


def make_router(store):
    # 다른 웹사이트가 브라우저를 통해 Raid 를 지우지 못하도록, 서버가 검증한 소유자 토큰이 있어야 한다.
    # Raid 자체는 소유자별로 나누지 않는다(단일 사용자 데이터).
    router = APIRouter(prefix="/api/raids", tags=["raids"], dependencies=[Depends(require_owner)])

    @router.get("", response_model=list[RaidOut])
    def list_raids():
        return store.list()

    @router.get("/{raid_id}", response_model=RaidOut)
    def get_raid(raid_id: int):
        raid = store.get(raid_id)
        if raid is None:
            raise _not_found()
        return raid

    @router.post("", response_model=RaidOut, status_code=201)
    def create_raid(body: RaidIn):
        analysis = unwrap(analyze(body))
        raid, overlaps = store.create(_fields(body), analysis)
        bus.publish("raid.created", source="raid", message=f"Raid #{raid['id']} 저장", raid_id=raid["id"],
                    verdict=analysis["verdict"], overlaps=[o["id"] for o in overlaps])
        return {**raid, "overlaps": overlaps}

    @router.put("/{raid_id}", response_model=RaidOut)
    def update_raid(raid_id: int, body: RaidIn):
        if store.get(raid_id) is None:
            raise _not_found()
        analysis = unwrap(analyze(body))
        raid, overlaps = store.update(raid_id, _fields(body), analysis)
        if raid is None:  # 분석하는 사이 다른 요청이 지운 경우
            raise _not_found()
        bus.publish("raid.updated", source="raid", message=f"Raid #{raid_id} 수정", raid_id=raid_id,
                    verdict=analysis["verdict"], overlaps=[o["id"] for o in overlaps])
        return {**raid, "overlaps": overlaps}

    @router.delete("/{raid_id}", status_code=204)
    def delete_raid(raid_id: int):
        if not store.delete(raid_id):
            raise _not_found()
        bus.publish("raid.deleted", source="raid", message=f"Raid #{raid_id} 삭제", raid_id=raid_id)

    return router
