"""Agent 공통: 실행 한도, 허용 Tool, LLM 출력 스키마, Tool 입력 검증.

판정은 LLM 이 아니라 judge.py 가 한다. 이 모듈의 상수는 Agent 가 폭주하지 않게 하는 안전 한도다.
"""

import re
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

# 재계획 횟수 상한. '최초 계획'은 세지 않는다 → 계획은 최대 1 + MAX_REPLANS 번, 같은 Tool 은 최대 1 + MAX_REPLANS 번 호출된다.
MAX_REPLANS = 3
MAX_TOOL_CALLS = 12  # 한 번의 실행에서 실제로 나가는 Tool 호출 수 (캐시로 재사용한 것은 세지 않는다)
RUN_TIMEOUT_S = 45
LLM_TIMEOUT_S = 25
MAX_MESSAGE_LEN = 1000
MAX_TURNS = 20  # 세션당 보관하는 대화 길이

STEPS = ("analyze", "plan", "execute", "judge", "respond")  # 사용자에게 보이는 5단계. verify(로깅 Agent 검증)는 execute 와 judge 사이에서 이벤트로만 남는다

# F3021: Worker 가 LLM 으로 판단할 수 있는 실패 — 인자를 고치면 결과가 달라질 수 있는 것만 (결과 없음 · 대상 없음 · 잘못된 입력)
FIXABLE_CODES = frozenset({"NO_RESULT", "NOT_FOUND", "BAD_ARGUMENT"})
WORKER_MAX_RETRIES = 2  # 같은 Tool 을 인자만 고쳐 다시 부르는 횟수 상한 (재계획 횟수와 별개)

# Agent 마다 LLM 을 호출하는 조건 (호출하지 않는 조건은 코드로 판단할 수 있는 상황이다)
LLM_POLICY = {
    "planner": {"calls": ["analyze: 자연어 요청에서 조건 추출 (규칙으로는 불가) — 인사·범위 밖 요청도 의도 분류를 위해 호출",
                          "explain: 판정이 확정된 뒤 보조 설명 (선택, 실패하면 템플릿)"],
                "never": ["작업 목록 생성·재계획 (규칙)", "판정 (judge.py)"]},
    "worker": {"calls": ["worker_decide: FIXABLE_CODES 실패이고, 고칠 수 있는 인자(free)가 있고, 재시도 상한 전일 때만"],
               "never": ["정상 경로", "UPSTREAM(서버·키 오류 등 치명적 실패)", "필수 인자 누락", "AMBIGUOUS(사용자에게 되묻는다)", "고정 인자 변경"]},
    "logger": {"calls": ["diagnose: 규칙이 이상으로 판정한 실행에만"],
               "never": ["이벤트 수집·저장", "이상 판정 (규칙)", "정상 실행"]},
}
AGENT_OF_PURPOSE = {"analyze": "planner", "explain": "planner", "worker_decide": "worker", "diagnose": "logger"}

# 계획에 넣을 수 있는 Tool. get_dawn 은 JUDGE 단계가 일출 조회에 쓴다. get_next_sunrise 등은 대화에서 쓰지 않는다.
ALLOWED_TOOLS = frozenset({"search_candidates", "get_show_details", "get_show_runtime", "search_places", "get_night_weather", "get_dawn", "get_free_busy"})
INTENTS = ("plan_raid", "ask_info", "smalltalk", "unsupported")


class Evidence(BaseModel):
    slot: str
    quote: str  # 사용자 메시지에서 그대로 인용한 구절


class LLMAnalysis(BaseModel):
    """ANALYZE 단계에서 LLM 이 채우는 구조. 메시지에 없는 값은 null 이어야 한다."""

    intent: Literal["plan_raid", "ask_info", "smalltalk", "unsupported"]
    show_query: str | None = None
    season: int | None = None
    episodes: list[int] | None = None
    place_query: str | None = None
    date: str | None = None
    start: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    intent_reason: str | None = None  # 의도를 그렇게 분류한 이유 한 문장 (이벤트의 판단 이유 필드로 남는다)


class WorkerDecision(BaseModel):
    """Worker LLM 의 판단. retry 일 때만 query 를 쓸 수 있고, 같은 Tool 의 free 인자만 바꿀 수 있다."""

    action: Literal["retry", "skip", "replan"]
    query: str | None = None
    reason: str = ""


_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _int_in(value, low, high):
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _text(value):
    return isinstance(value, str) and 1 <= len(value.strip()) <= 100


# Tool 별 입력 검증. 오류 문장을 돌려주고, 올바르면 None.
def validate_tool_args(tool, args):
    if tool not in ALLOWED_TOOLS:
        return f"허용되지 않은 Tool 입니다: {tool}"
    if tool in ("search_candidates", "search_places"):
        return None if set(args) == {"query"} and _text(args["query"]) else "query 는 1~100자 문자열이어야 합니다."
    if tool == "get_show_details":
        return None if set(args) == {"show_id"} and _int_in(args["show_id"], 1, 10**9) else "show_id 는 양의 정수여야 합니다."
    if tool == "get_show_runtime":
        ok = set(args) == {"show_id", "season"} and _int_in(args["show_id"], 1, 10**9) and _int_in(args["season"], 1, 100)
        return None if ok else "show_id 와 season(1~100)이 필요합니다."
    if tool == "get_night_weather":
        ok = (_text(args.get("area")) and _DATE.match(str(args.get("date"))) and _int_in(args.get("hour"), 0, 23)
              and isinstance(args.get("lat"), (int, float)) and isinstance(args.get("lon"), (int, float))
              and -90 <= args["lat"] <= 90 and -180 <= args["lon"] <= 180)
        return None if ok else "area, date(YYYY-MM-DD), hour(0~23), lat, lon 이 필요합니다."
    if tool == "get_free_busy":
        try:
            ZoneInfo(str(args.get("tz")))
            ok = set(args) == {"date", "tz"} and bool(_DATE.match(str(args["date"])))
        except Exception:  # noqa: BLE001
            ok = False
        return None if ok else "date(YYYY-MM-DD)와 tz(IANA 이름)가 필요합니다."
    return None  # get_dawn: JUDGE 가 analysis.analyze 로 호출하며 자체 검증이 있다
