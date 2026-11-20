"""실제 Google Calendar 확인 (F3023). DAWNBREAK_LIVE=1 이고 scripts.google_connect 로 연결된 상태에서만 실행한다.

- 자격 증명·토큰은 backend/.env 와 개발 DB 의 google_oauth 표에서만 읽고 출력하지 않는다 (DB 는 읽기만 한다).
- Agent 는 가짜 LLM 이고 다른 외부 API 는 녹화본이다. 일정 조회·등록만 진짜 Google 이다. 테스트 일정은 마지막에 지운다.
"""

import os
from pathlib import Path

import pytest
from dotenv import dotenv_values

from app import tools
from app.google_calendar import API, GoogleCalendar
from tests.conftest import FakeLLM
from tests.test_agent import MSG, chat, drain, good, world

pytestmark = pytest.mark.skipif(os.getenv("DAWNBREAK_LIVE") != "1", reason="실제 Google 호출은 DAWNBREAK_LIVE=1 일 때만")

RAID_ID = 987655
TOKEN_DB = Path(__file__).resolve().parents[3] / "data" / "dawnbreak.db"  # 연결 스크립트가 토큰을 저장한 개발 DB (테스트 환경은 DB_PATH 를 임시 DB 로 바꾼다)


@pytest.fixture
def google():
    cfg = dotenv_values(Path(__file__).resolve().parents[2] / ".env")
    if not all(cfg.get(k) for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI")):
        pytest.skip("backend/.env 에 Google 설정이 없습니다")
    cal = GoogleCalendar(cfg["GOOGLE_CLIENT_ID"], cfg["GOOGLE_CLIENT_SECRET"], cfg["GOOGLE_REDIRECT_URI"], str(TOKEN_DB))
    if not cal.is_authorized():
        pytest.skip("Google 계정이 연결되지 않았습니다 (python -m scripts.google_connect)")
    yield cal
    cal._call("DELETE", f"{API}/dbraid{RAID_ID}")  # 실패해도(이미 없음) 무시한다


def test_agent_reflects_a_real_google_event_in_the_schedule_check_without_changing_the_verdict(google, agent_client, fake_http):
    fake_http(*world())
    client = agent_client(FakeLLM([good()]))
    tools.set_calendar(google, tools._CAL["raids"])                                              # 일정 구현체만 Google 로 바꾼다 (Tool·Agent 는 그대로)
    base = chat(client, MSG, timeout=60)
    assert base["result"]["card"]["verdict"] == "SUCCESS"
    assert base["result"]["card"]["schedule"]["checked"] is True and base["result"]["card"]["schedule"]["conflicts"] == []

    google.insert("DAWN BREAK 충돌 확인(자동 삭제)", "2026-11-20T23:30:00+09:00", "2026-11-21T00:30:00+09:00", RAID_ID)
    drain(client)
    run = chat(client, MSG, timeout=60)
    card = run["result"]["card"]
    assert card["verdict"] == "SUCCESS"                                                          # 판정은 그대로
    assert card["schedule"]["checked"] is True and card["schedule"]["conflicts"][0]["summary"].startswith("DAWN BREAK 충돌 확인")
    assert "이미 등록된 일정과 시간이 겹쳐요" in run["result"]["text"]
    assert not any(f["rule"] == "unplanned_tool_call" for f in run["inspection"]["findings"])    # 계획된 Tool 이므로 계획 외 호출이 아니다
