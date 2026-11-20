"""체크리스트 증빙 파일을 실제 실행 결과로 만든다 (임시 DB, 실제 외부 API).

    .venv/bin/python -m scripts.capture_evidence

- docs/evidence/tool-calls.md : Tool 목록(이름·종류·설명·입력)과 Tool 별 정상 호출 1회 + 실패 호출(잘못된 입력) 반환값 (#1~#4, #8 일부)
- docs/evidence/graph.mmd     : LangGraph 구조 (#6)
반환값은 길어서 앞부분만 싣는다(잘랐다고 표시). 키·토큰은 어디에도 없다.
"""

import json
import os
import time
from pathlib import Path

os.environ["DAWNBREAK_DB"] = ":memory:"
os.environ["GMS_API_KEY"] = ""

from app import http_client  # noqa: E402
from app.agent.graph import Agent  # noqa: E402
from app.agent.llm import UnavailableLLM  # noqa: E402
from app.calendar_store import LocalCalendar  # noqa: E402
from app.raid_store import RaidStore  # noqa: E402
from app.tools import catalog, run_tool, set_calendar  # noqa: E402

EVIDENCE = Path(__file__).resolve().parents[2] / "docs" / "evidence"

# 정상 호출 / 실패 호출(잘못된 입력). 날짜는 실행하는 날 기준으로 만든다.
NORMAL = {
    "search_candidates": {"query": "Stranger Things"},
    "get_show_details": {"show_id": 2993},
    "get_show_runtime": {"show_id": 2993, "season": 1},
    "get_dawn": {"area": "Seoul", "date": "{today}", "start": "23:00"},
    "search_places": {"query": "Seoul"},
    "get_next_sunrise": {"lat": 37.5667, "lon": 126.9783},
    "get_night_weather": {"area": "Seoul", "date": "{today}", "hour": 23},
    "get_free_busy": {"date": "{today}", "tz": "Asia/Seoul"},
    "create_calendar_event": {"raid_id": 999},  # 저장된 Raid 가 없는 임시 DB — NOT_FOUND 가 정상 응답 형식이다
}
BAD = {
    "search_candidates": {"date": "soon"},
    "get_show_details": {"show_id": "x"},
    "get_show_runtime": {"show_id": 2993, "season": "x"},
    "get_dawn": {"area": "Seoul", "date": "2026-13-40", "start": "25:00"},
    "search_places": {"query": ""},
    "get_next_sunrise": {"lat": "x", "lon": 0},
    "get_night_weather": {"area": "Seoul", "date": "bad", "hour": 99},
    "get_free_busy": {"date": "bad"},
    "create_calendar_event": {"raid_id": "x"},
}


def show(result, limit=520):
    text = json.dumps(result, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + f" …(이하 {len(text) - limit}자 생략)"


def main():
    from datetime import date

    today = date.today().isoformat()
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    http_client.set_http(http_client.LiveHttp())
    set_calendar(LocalCalendar(":memory:"), RaidStore(":memory:"))
    lines = ["# Tool 호출 증빙 (실제 실행 결과)", "", f"실행 일시: {time.strftime('%Y-%m-%d %H:%M')} (로컬) · 실제 외부 API · 임시 DB. 기준 날짜(오늘) = {today}.", "",
             "## Agent 에 넘기는 Tool 목록 (이름 · 종류 · 설명 · 입력 스키마)", "", "| 이름 | 종류 | 설명 | 입력 |", "|---|---|---|---|"]
    for t in catalog():
        lines.append(f"| `{t['name']}` | {t['kind']} | {t['description']} | `{json.dumps(t['parameters'], ensure_ascii=False)}` |")
    lines += ["", "외부 API 툴은 키가 필요 없는 공개 API 라 '키 비움' 실패는 없다. 모든 실패는 아래처럼 예외 없이 `{ok:false, error:{code,message}}` 로 돌아온다.",
             "※ `create_calendar_event` 의 '정상 호출' 예는 저장된 Raid 가 없는 임시 DB 라서 `NOT_FOUND`(정상적인 실패 응답 형식)로 돌아온다. 성공 호출(등록·중복 등록)은 `backend/tests/test_calendar.py` 에서 확인한다.", ""]
    for t in catalog():
        name = t["name"]
        normal = {k: (v.format(today=today) if isinstance(v, str) else v) for k, v in NORMAL[name].items()}
        lines += [f"## `{name}`", "", f"- 정상 호출 `{json.dumps(normal, ensure_ascii=False)}`", "", "  ```", f"  {show(run_tool(name, **normal))}", "  ```", "",
                  f"- 실패 호출(잘못된 입력) `{json.dumps(BAD[name], ensure_ascii=False)}`", "", "  ```", f"  {show(run_tool(name, **BAD[name]))}", "  ```", ""]
        time.sleep(0.6)  # TVMaze 한도(10초에 20회)를 넘지 않게
    (EVIDENCE / "tool-calls.md").write_text("\n".join(lines), encoding="utf-8")
    (EVIDENCE / "graph.mmd").write_text(Agent(UnavailableLLM()).mermaid(), encoding="utf-8")
    print("docs/evidence/tool-calls.md, graph.mmd 생성")


if __name__ == "__main__":
    main()
