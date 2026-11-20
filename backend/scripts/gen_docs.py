"""Tool 정의서(docs/TOOLS.md)와 API 명세서(docs/API.md)를 코드에서 생성한다.

    .venv/bin/python -m scripts.gen_docs

Tool 이름·종류·설명·입력 파라미터는 tools.catalog(), API 경로·메서드·요청/응답 스키마는 FastAPI 의 OpenAPI 에서 그대로 가져온다 (손으로 쓴 표가 코드와 어긋나지 않게).
출력 구조와 실패 케이스 설명만 아래 OUTPUTS 에 사람이 적고, tests/test_checklist_items.py 가 '모든 Tool 이 실패 응답 모양을 지키는지'를 검증한다.
"""

import os
from pathlib import Path

os.environ.setdefault("GMS_API_KEY", "")  # 문서 생성에는 LLM 이 필요 없다
os.environ["DAWNBREAK_DB"] = ":memory:"  # app.main 은 import 할 때 기본 DB 로 앱을 만든다 → 개발 DB(data/dawnbreak.db)를 건드리지 않게 먼저 막는다

from app.main import create_app  # noqa: E402
from app.tools import catalog  # noqa: E402

DOCS = Path(__file__).resolve().parents[2] / "docs"

OUTPUTS = {
    "search_candidates": ("{mode, query, requested_date, actual_date, estimated, country, shows:[{show_id, title, season, number, episode_name, premiered, genres, average_runtime, image}]}",
                          "BAD_ARGUMENT(날짜 형식), NO_RESULT(검색 결과 없음), UPSTREAM(TVMaze 오류·429)"),
    "get_show_details": ("{show_id, title, genres, status, premiered, average_runtime, rating, image, url, seasons:[{season, episode_count, premiere_date}], source}  — average_runtime 은 표시용이며 계산에 쓰지 않는다",
                         "BAD_ARGUMENT(id 가 숫자 아님), NO_RESULT(작품 없음), UPSTREAM"),
    "get_show_runtime": ("{show_id, title, season, genres, url, episodes:[{season, number, name, runtime|null}], scope}  — 러닝타임이 비어 있으면 null 로 두고 값을 만들지 않는다",
                         "BAD_ARGUMENT, NO_RESULT(시즌·회차 없음), NO_RUNTIME(모든 회차의 러닝타임이 비어 있음), UPSTREAM"),
    "get_dawn": ("{area, resolved_name, lat, lon, tz, start_at, start_ambiguous, sunrise_at, day_sunrise_at, day_sunset_at, source}  — sunrise_at 은 시작 이후 첫 일출, 모든 시각은 오프셋이 붙은 ISO",
                 "BAD_ARGUMENT(시각 형식·DST 로 존재하지 않는 시각), NO_RESULT/AMBIGUOUS(도시 특정 불가), NO_SUNRISE(극야·백야), UPSTREAM"),
    "search_places": ("{query, places:[{name, region, country, kind, lat, lon}], source}  — 도시(city/town)를 앞에 둔다",
                      "BAD_ARGUMENT(빈 이름), NO_RESULT, UPSTREAM"),
    "get_next_sunrise": ("{lat, lon, tz, now, sunrise_at, source}", "BAD_ARGUMENT(시간대 없는 시각), NO_SUNRISE, UPSTREAM"),
    "get_night_weather": ("{area, resolved_name, date, hour, timezone, temperature_c, precipitation_mm, precip_probability, cloud_cover_pct, weather_code, condition, source}  — 표시용이며 러닝타임·일출 계산에 쓰지 않는다",
                          "BAD_ARGUMENT(날짜·시각), NO_RESULT(예보 범위 밖·해당 시각 값 없음), UPSTREAM"),
    "get_free_busy": ("{date, tz, busy:[{start, end, summary}]}  — 그 도시 현지 날짜와 겹치는 일정. 일정이 없으면 busy 는 빈 목록이고, 못 읽었으면 실패다", "BAD_ARGUMENT(날짜·시간대), UPSTREAM(저장소 오류)"),
    "create_calendar_event": ("{event_id, created, raid_id, summary, start, end}  — 입력은 raid_id 하나, 제목·시각은 Raid 에서 읽는다. 같은 Raid 는 한 번만 등록한다(created=false)",
                              "BAD_ARGUMENT(id 형식·시각 없음), NOT_FOUND(Raid 없음), UPSTREAM"),
}
# (메서드, 경로) → 설명 / 응답 요약. 새 경로가 생겼는데 여기에 없으면 문서 생성이 실패한다 (문서가 코드보다 뒤처지지 않게).
ROUTES = {
    ("POST", "/api/session"): ("소유자 토큰과 세션 발급 (인증 없이 호출)", "{session_id, owner_token, reused}"),
    ("GET", "/api/health"): ("상태 확인", "{status}"),
    ("POST", "/api/chat"): ("Commander Console 요청 시작 (실행은 백그라운드). 같은 세션에 진행 중인 실행이 있으면 409, 서버가 바쁘면 503", "202 {run_id, status}"),
    ("GET", "/api/chat/runs/{run_id}"): ("실행 상태 조회: steps · plan · tool_calls · replans · inspection · diagnosis · result · error", "실행 스냅샷"),
    ("DELETE", "/api/chat/runs/{run_id}"): ("실행 취소", "{cancelled}"),
    ("GET", "/api/chat/history"): ("현재 세션의 대화 기록, 진행 중 실행, 서버가 기억하는 확정 조건(context)", "{messages, active_run, context}"),
    ("DELETE", "/api/chat/history"): ("대화 기록과 저장된 조건 삭제 (진행 중이면 409)", "{cleared}"),
    ("GET", "/api/chat/graph"): ("LangGraph 구조 (mermaid)", "{steps, mermaid}"),
    ("POST", "/api/raid/judge"): ("Raid 판정 (judge.py). 서버가 일출을 조회해 계산한다", "JudgeResponse"),
    ("GET", "/api/places"): ("도시 검색 (search_places)", "{query, places}"),
    ("GET", "/api/dawn"): ("시작 시각 이후 첫 일출 (get_dawn)", "일출 정보"),
    ("GET", "/api/sunrise/next"): ("좌표의 다음 일출 (get_next_sunrise)", "{sunrise_at, tz}"),
    ("GET", "/api/weather"): ("그날 밤 날씨 (get_night_weather, 표시용)", "날씨 정보"),
    ("GET", "/api/intel/shows"): ("작품 검색 (search_candidates)", "{shows}"),
    ("GET", "/api/intel/shows/{show_id}"): ("작품 상세와 시즌 목록 (get_show_details)", "작품 정보"),
    ("GET", "/api/intel/shows/{show_id}/episodes"): ("시즌의 에피소드와 러닝타임 (get_show_runtime)", "{episodes}"),
    ("GET", "/api/raids"): ("저장된 Raid 목록 (겹치는 Raid id 포함)", "[RaidOut]"),
    ("POST", "/api/raids"): ("Raid 저장. 서버가 판정을 다시 계산해 스냅샷으로 저장하고 겹치는 Raid 를 함께 알린다", "RaidOut"),
    ("GET", "/api/raids/{raid_id}"): ("Raid 상세", "RaidOut"),
    ("PUT", "/api/raids/{raid_id}"): ("Raid 수정 (판정을 다시 계산)", "RaidOut"),
    ("DELETE", "/api/raids/{raid_id}"): ("Raid 삭제", "204"),
    ("GET", "/api/logs"): ("내 실행 로그 세션 목록", "[{session_id, events, started_at, warnings, errors}]"),
    ("GET", "/api/logs/{session_id}"): ("세션 상세 — 이벤트를 발생 순서대로", "{session_id, events}"),
    ("DELETE", "/api/logs/{session_id}"): ("세션 로그 삭제 (로그 수정 API 는 없다)", "204"),
    ("GET", "/api/monitor/summary"): ("System Monitor 집계: API 상태 · 이상 징후 · 판정 불가 규칙 · Agent 요약 · 진단", "집계"),
    ("GET", "/api/calendar/busy"): ("그 도시 현지 날짜의 일정 조회 (get_free_busy)", "{date, tz, busy}"),
    ("POST", "/api/calendar/events"): ("Raid 를 일정에 등록 (create_calendar_event). 식별자만 받고 제목·시각은 서버가 Raid 에서 읽는다", "201 {event_id, created, ...}"),
}
AGENT_TOOLS = {"search_candidates", "get_show_details", "get_show_runtime", "search_places", "get_night_weather", "get_dawn", "get_free_busy"}


def tools_md():
    lines = ["# Tool 정의서", "", "> 이 문서는 `backend/scripts/gen_docs.py` 가 `app/tools.py` 의 레지스트리(`catalog()`)에서 생성한다. 직접 고치지 말고 코드를 고친 뒤 다시 생성한다.", "",
             "## 공통 규약", "",
             "- 모든 Tool 은 `run_tool(name, **args)` 하나로 호출하고, **예외를 밖으로 던지지 않는다.**",
             "- 성공: `{\"ok\": true, \"data\": {...}}` / 실패: `{\"ok\": false, \"error\": {\"code\": \"...\", \"message\": \"...\"}}` (message 는 사용자에게 보여도 되는 문장만 담는다)",
             "- 실패 코드: `BAD_ARGUMENT` 잘못된 입력 · `NO_RESULT` 결과 없음 · `NOT_FOUND` 대상 없음 · `NO_RUNTIME` 러닝타임 없음 · `NO_SUNRISE` 일출 없음 · `AMBIGUOUS` 모호함 · `UPSTREAM` 외부 서버·저장소 오류",
             "- `run_tool` 은 호출마다 `tool.call` · `tool.result`(소요 시간·성공 여부·코드) 이벤트를 남긴다. 예외가 나면 `tool.error`(예외 유형만) 후 `UPSTREAM` 실패로 바꾼다.",
             "- 외부 API 는 모두 키가 필요 없는 공개 API 다. 그래서 'API 키 없음' 실패는 Tool 이 아니라 LLM(GMS) 쪽에만 있다 (`NOT_CONFIGURED`, VERIFICATION.md 참고).", "",
             "## 종류", "",
             "- **외부 API 툴 (`external`)**: 외부 서비스를 호출한다. 필수 구현 대상.",
             "- **로컬 서버 API 툴 (`local`)**: 이 서비스가 가진 저장소(일정·Raid)를 감싼다 (F3023, 심화).", "",
             "| 이름 | 종류 | Agent 계획에서 사용 | 설명 |", "|---|---|---|---|"]
    for t in catalog():
        lines.append(f"| `{t['name']}` | {t['kind']} | {'예' if t['name'] in AGENT_TOOLS else '아니오 (API 전용)'} | {t['description']} |")
    for t in catalog():
        out, fails = OUTPUTS[t["name"]]
        lines += ["", f"## `{t['name']}` ({t['kind']})", "", t["description"], "", "**입력**", "", "| 파라미터 | 형식 |", "|---|---|"]
        lines += [f"| `{k}` | {v} |" for k, v in t["parameters"].items()]
        lines += ["", f"**성공 출력 (`data`)**: {out}", "", f"**실패 케이스**: {fails}"]
    lines += ["", "## 등록과 확장 방법", "",
              "1. `app/tools.py` 에 함수를 만든다. 함수는 `ok(data)` 또는 `fail(code, message)` 만 돌려준다.",
              "2. `TOOLS_FN` 에 이름으로 등록하고, `TOOLS` 에 이름·종류·설명·입력 형식을 적는다 (Agent 에는 이 명세만 넘어간다).",
              "3. Agent 가 쓸 Tool 이면 `app/agent/schemas.py` 의 `ALLOWED_TOOLS` 와 `validate_tool_args` 에 추가하고, `planner.make_tasks` 가 작업으로 만들게 한다. 계획에 없는 Tool 은 Worker 의 호출 관문이 막는다.",
              "4. `tests/test_checklist_items.py::test_every_tool_returns_failure_shape_on_bad_input_without_raising` 의 입력 표에 한 줄을 추가한다 (등록된 Tool 과 표의 이름이 다르면 테스트가 실패한다).",
              "", "### 일정 구현체 교체 (F3023)", "",
              "일정 Tool 은 `CalendarProvider` 두 메서드(`busy(day, tz)`, `insert(summary, start, end, raid_id)`)만 안다. `app/main.py` 의 `set_calendar(LocalCalendar(...), store)` 를 다른 구현체로 바꾸면 Tool 의 입출력은 그대로다 (`tests/test_calendar.py::test_swapping_the_provider_keeps_the_tool_input_and_output_shape`). **Google Calendar 구현체는 OAuth 자격 증명이 없어 만들지 않았다.**", ""]
    return "\n".join(lines)


def schema_name(ref):
    return ref.rsplit("/", 1)[-1]


def short(schema):
    if not schema:
        return "-"
    if "$ref" in schema:
        return f"`{schema_name(schema['$ref'])}`"
    if schema.get("type") == "array":
        return f"[{short(schema.get('items'))}]"
    return schema.get("type", "object")


def api_md():
    app = create_app(":memory:")
    spec = app.openapi()
    lines = ["# API 명세서", "", "> 이 문서는 `backend/scripts/gen_docs.py` 가 FastAPI 의 OpenAPI(`/openapi.json`, `/docs`)에서 생성한다. 실행 중인 서버의 `/docs` 와 같은 내용이다.", "",
             "## 공통", "",
             "- 모든 `/api/*`(세션 발급과 `/api/health` 제외)는 서버가 발급한 **소유자 토큰**이 있어야 한다: 헤더 `X-Owner-Token`, `X-Session-Id`. 없거나 위조되면 `401`.",
             "- 오류 본문: `{\"detail\": {\"code\": \"...\", \"message\": \"...\"}}` — message 는 사용자에게 보여도 되는 문장이고 내부 예외·스택·키는 담지 않는다.",
             "- 입력 검증 실패는 `422`. 존재하지 않거나 **다른 소유자의** 대화·실행은 `404`.", "",
             "| 메서드 | 경로 | 설명 | 요청 본문 | 응답 |", "|---|---|---|---|---|"]
    rows = []
    for path, methods in sorted(spec["paths"].items()):
        for method, op in methods.items():
            body = (op.get("requestBody", {}).get("content", {}).get("application/json", {}) or {}).get("schema")
            ok = next((r for code, r in op["responses"].items() if code.startswith("2")), {})
            resp = (ok.get("content", {}).get("application/json", {}) or {}).get("schema")
            key = (method.upper(), path)
            assert key in ROUTES, f"API 문서에 설명이 없는 경로: {key} — scripts/gen_docs.py 의 ROUTES 에 추가하세요"
            summary, response = ROUTES[key]
            rows.append((path, method.upper(), summary, short(body) if body else "-", short(resp) if resp else response))
    for path, method, summary, body, resp in rows:
        lines.append(f"| {method} | `{path}` | {summary} | {body} | {resp} |")
    lines += ["", "## 스키마", ""]
    for name, schema in sorted(spec["components"]["schemas"].items()):
        if name in ("HTTPValidationError", "ValidationError"):
            continue
        lines += [f"### `{name}`", "", "| 필드 | 형식 | 필수 |", "|---|---|---|"]
        required = set(schema.get("required", []))
        for field, prop in schema.get("properties", {}).items():
            kind = short(prop) if ("$ref" in prop or prop.get("type") == "array") else (prop.get("type") or " | ".join(short(a) for a in prop.get("anyOf", [])) or "-")
            lines.append(f"| `{field}` | {kind} | {'예' if field in required else '아니오'} |")
        lines.append("")
    lines += ["## Agent 실행과 로그 관리", "",
              "- **계획·실행**: `POST /api/chat`(202, `run_id`) → `GET /api/chat/runs/{id}` 를 폴링하면 `steps`(실제 단계 상태) · `plan` · `tool_calls` · `replans` · `inspection`(로깅 Agent 검증) · `diagnosis`(LLM 진단, 판정과 분리) · `result` · `error` 를 읽는다. `DELETE /api/chat/runs/{id}` 는 취소.",
              "- **대화**: `GET/DELETE /api/chat/history` (대화 기록과 서버가 기억하는 확정 조건 `context`), `GET /api/chat/graph`(LangGraph 구조).",
              "- **실행 로그**: `/api/logs`(세션 목록·상세·삭제 — 수정 API 는 없다), `/api/monitor/summary`(집계·이상 징후·Agent 요약).", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    DOCS.mkdir(exist_ok=True)
    (DOCS / "TOOLS.md").write_text(tools_md(), encoding="utf-8")
    (DOCS / "API.md").write_text(api_md(), encoding="utf-8")
    print("docs/TOOLS.md, docs/API.md 생성")
