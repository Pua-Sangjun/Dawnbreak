"""PLANNER: 사용자 요청(분석된 조건)을 '작업 목록'으로 분해하고, Worker 가 못 푼 실패를 받아 재계획한다. 규칙 기반이다 (LLM 을 쓰지 않는다).

작업(Task) 형식 — Planner → Worker
    {id, kind, tool, args, fixed, free, optional, purpose}
    args  : 지금 알고 있는 인자 (앞선 작업의 결과로 정해지는 값은 없다 — Worker 가 실행할 때 채운다)
    fixed : 바꿀 수 없는 인자 이름 (사용자 조건으로 정해졌거나 앞선 Tool 결과로 정해진 값)
    free  : Worker 가 LLM 판단으로 고쳐 다시 부를 수 있는 인자 이름 (검색어)
현재 상태에서 '아직 확인하지 못한 것'만 작업으로 만든다 → 이미 확보한 결과는 다시 부르지 않는다(F3009).
"""

from datetime import datetime

from ..clock import today
from . import executor
from .analyzer import clean
from .schemas import ALLOWED_TOOLS

WEATHER_WINDOW_DAYS = 14  # Open-Meteo 예보 범위. 이 밖의 날짜는 호출해도 실패하므로 계획에서 뺀다


def weather_in_range(day):
    try:
        delta = abs((datetime.strptime(day, "%Y-%m-%d").date() - today()).days)
    except (TypeError, ValueError):
        return False
    return delta <= WEATHER_WINDOW_DAYS


def _query(state, key):
    """검색어 변형 단계(variant_index)에 맞는 검색어. 재계획이 NO_RESULT 로 일어날 때마다 다음 변형으로 넘어간다."""
    queries = executor.query_variants(state["conditions"][f"{key}_query"])
    index = min((state.get("variant_index") or {}).get(key, 0), len(queries) - 1)
    return queries[index], index, len(queries)


def make_tasks(state):
    intent = state["analysis"]["intent"]
    if intent not in ("plan_raid", "ask_info"):
        return []
    c, r = state["conditions"], state.get("resolved", {})
    tasks = []

    def add(kind, tool, args, fixed, free, purpose, **extra):
        tasks.append({"id": f"t{len(tasks) + 1}", "kind": kind, "tool": tool, "args": args, "fixed": fixed, "free": free, "purpose": purpose, **extra})

    if not r.get("show"):
        add("show", "search_candidates", {"query": _query(state, "show")[0]}, [], ["query"], "작품 후보 검색")
    if not r.get("seasons"):
        add("details", "get_show_details", {}, ["show_id"], [], "시즌 구성 확인")
    if intent == "ask_info":
        return tasks
    if not r.get("episodes"):
        add("runtime", "get_show_runtime", {"season": c.get("season")}, ["show_id", "season"], [], "에피소드 러닝타임 조회")
    if not r.get("place"):
        add("place", "search_places", {"query": _query(state, "place")[0]}, [], ["query"], "도시 좌표 확인")
    if c.get("start") and "weather" not in r and weather_in_range(c.get("date")):
        add("weather", "get_night_weather", {"date": c["date"]}, ["area", "date", "hour", "lat", "lon"], [], "시작 시각 날씨 (참고 정보)", optional=True)
    add("judge", "get_dawn", {}, ["area", "date", "start", "lat", "lon"], [], "일출 조회와 판정 (judge.py)", via="judge")
    if c.get("start"):  # 시작 시각이 있어 시청 구간이 정해질 때만 일정 충돌을 본다 (일정 조회 실패 시 종합 적합성은 미확정)
        add("schedule", "get_free_busy", {"date": c["date"]}, ["date", "tz"], [], "저장된 일정과 겹치는지 확인", optional=True, via="judge")
    assert all(t["tool"] in ALLOWED_TOOLS for t in tasks)  # 허용 목록 밖의 Tool 은 작업 목록에 들어갈 수 없다
    return tasks


def make_alt_tasks(state):
    """제약 불충족 재계획(F3009)의 작업 목록. Tool 이 아니라 판정 엔진(judge.py)으로 대안 후보를 만들고 다시 판정하는 한 개의 작업이다.

    fixed: 바꾸지 않는 것(작품·시즌·도시·날짜·제약 규칙, 그리고 사용자가 잠근 변수), free: 탐색 대상 변수.
    """
    locked = list(state["conditions"].get("locked") or [])
    return [{"id": "t1", "kind": "alternatives", "tool": "judge.py", "args": {}, "fixed": ["show", "season", "place", "date", "deadline", *locked],
             "free": [v for v in ("start", "episodes") if v not in locked], "purpose": "제약 불충족 대안 탐색·재판정", "via": "judge", "local": True}]


def make_plan(state):  # 이전 이름 호환
    return make_tasks(state)


def task_summary(tasks):
    """Agent 간 메시지·이벤트에 남기는 작업 목록 요약 (인자 값은 남기지 않고 이름만)."""
    return [{"id": t["id"], "tool": t["tool"], "fixed": t["fixed"], "free": t["free"]} for t in tasks]


def receive(failure, state):
    """Worker 가 스스로 해결하지 못한 실패를 받아 다음 행동을 정한다 (재계획·되묻기·중단).

    - UPSTREAM(서버·네트워크 오류): 같은 작업을 다시 계획 (재계획)
    - NO_RESULT: 다른 검색어 변형이 남아 있으면 재계획, 없으면 사용자에게 되묻는다
    - 그 밖(대상 없음·잘못된 입력 등): 다시 해도 같은 결과이므로 안내하고 멈춘다
    """
    kind, tool, code, message = failure["kind"], failure["tool"], failure["code"], failure["message"]
    if code == "UPSTREAM":
        return executor.recoverable(kind, tool, code)
    if code == "NO_RESULT" and kind in ("show", "place"):
        _, index, total = _query(state, kind)
        if index + 1 < total:
            return executor.recoverable(kind, tool, code)
        label = clean(state["conditions"][f"{kind}_query"], 60)
        if kind == "show":
            return executor.clarify("show", f"'{label}' 작품을 TVMaze에서 찾지 못했어요. 영문 제목으로 다시 알려 주시겠어요?")
        return executor.clarify("place", f"'{label}' 도시를 찾지 못했어요. 다른 이름이나 영문 이름으로 알려 주시겠어요?")
    return executor.failed(code, message)
