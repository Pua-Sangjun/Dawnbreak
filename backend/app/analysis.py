"""레이드 분석: 일출 조회 → 판정 → 경고. 판정 API 와 Raid 저장이 같은 경로를 쓴다 (판정 계산은 judge.py 한 곳).

마감 규칙: 시작 시각 이후 첫 일출. 시작이 없으면 해당 날짜 12:00 이후 첫 일출(=그 밤의 일출)까지 늦어도 몇 시에 시작해야 하는지만 역산한다.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from .judge import is_daytime_start, judge
from .tools import ok, run_tool

NOON = "12:00"


def analyze(req):
    """req: JudgeRequest(또는 그 하위 모델). 성공하면 ok(JudgeResponse 모양의 dict)."""
    dawn = run_tool("get_dawn", area=req.area, date=req.date, start=req.start or NOON, lat=req.lat, lon=req.lon)
    if not dawn["ok"]:
        return dawn
    info = dawn["data"]
    tz = ZoneInfo(info["tz"])
    sunrise_at = datetime.fromisoformat(info["sunrise_at"])
    start_at = datetime.fromisoformat(info["start_at"]) if req.start else None

    judged = judge([e.model_dump() for e in req.episodes], sunrise_at, start_at, tz=tz)
    if not judged["ok"]:
        return judged
    result = judged["data"]

    warnings = []
    if start_at is not None:
        day_sunrise = datetime.fromisoformat(info["day_sunrise_at"]) if info["day_sunrise_at"] else None
        day_sunset = datetime.fromisoformat(info["day_sunset_at"]) if info["day_sunset_at"] else None
        if is_daytime_start(start_at, day_sunrise, day_sunset):
            warnings.append("DAYTIME_START")
        if info["start_ambiguous"]:
            warnings.append("START_AMBIGUOUS")
    if result["excluded"]:
        warnings.append("EPISODES_EXCLUDED")

    return ok({**result,
               "place": {"resolved_name": info["resolved_name"], "tz": info["tz"], "lat": info["lat"], "lon": info["lon"]},
               "start_provided": req.start is not None, "warnings": warnings, "sources": [info["source"]]})
