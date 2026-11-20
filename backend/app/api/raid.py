"""Raid Analysis: 일출 조회, 날씨 조회, 도시 검색, 레이드 판정.

날씨는 /api/weather 로 따로 조회한다. /api/raid/judge 는 날씨를 호출하지 않으므로
날씨 API 가 실패해도 판정은 영향받지 않는다.
"""

from fastapi import APIRouter, Query

from ..analysis import NOON, analyze
from ..schemas import JudgeRequest, JudgeResponse
from ..tools import run_tool
from .common import unwrap

router = APIRouter(prefix="/api", tags=["raid"])

AREA = Query(min_length=1, max_length=100)
DATE = Query(pattern=r"^\d{4}-\d{2}-\d{2}$")
LAT = Query(default=None, ge=-90, le=90)
LON = Query(default=None, ge=-180, le=180)


@router.get("/places")
def places(q: str = Query(min_length=1, max_length=100)):
    return unwrap(run_tool("search_places", query=q))


@router.get("/sunrise/next")
def next_sunrise(lat: float = Query(ge=-90, le=90), lon: float = Query(ge=-180, le=180)):
    return unwrap(run_tool("get_next_sunrise", lat=lat, lon=lon))


@router.get("/dawn")
def dawn(area: str = AREA, date: str = DATE, start: str = Query(default=NOON, pattern=r"^([01]\d|2[0-3]):[0-5]\d$"),
         lat: float | None = LAT, lon: float | None = LON):
    return unwrap(run_tool("get_dawn", area=area, date=date, start=start, lat=lat, lon=lon))


@router.get("/weather")
def weather(area: str = AREA, date: str = DATE, hour: int = Query(ge=0, le=23),
            lat: float | None = LAT, lon: float | None = LON):
    return unwrap(run_tool("get_night_weather", area=area, date=date, hour=hour, lat=lat, lon=lon))


@router.post("/raid/judge", response_model=JudgeResponse)
def raid_judge(req: JudgeRequest):
    return unwrap(analyze(req))
