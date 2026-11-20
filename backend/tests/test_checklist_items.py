"""셀프 체크리스트 중 기존 테스트로 직접 증명되지 않던 항목 (#15 구독 해제, #16 로깅 Agent 의 LLM, #18 로그 수정 API 부재, #1 Tool 목록)."""

from app import tools
from app.events import bus
from tests.conftest import FakeLLM
from tests.test_agent import MSG, chat, good, world


def test_main_agent_works_without_the_logging_agent_subscribed(agent_client, fake_http):
    """#15: 로깅 Agent 구독을 해제해도 메인 Agent 는 정상 동작한다. 근거 이벤트가 없으니 검증은 '판정 불가'다."""
    fake_http(*world())
    llm = FakeLLM([good()])
    client = agent_client(llm)
    bus._subscribers.clear()
    run = chat(client, MSG)
    assert run["status"] == "completed" and run["result"]["card"]["verdict"] == "SUCCESS"
    assert run["inspection"]["status"] == "not_evaluable" and llm.diagnose_calls == []


def test_logging_agent_never_calls_an_llm_while_collecting(agent_client, fake_http, monkeypatch):
    """#16: 이벤트 수집·저장(on_event)은 LLM 객체를 알지도 못한다. LLM 호출은 규칙이 이상으로 판정한 실행의 진단뿐이다."""
    import app.logging_agent as module
    assert not any(name in vars(module) for name in ("GmsLLM", "llm_from_env", "ChatOpenAI", "LLMError"))
    fake_http(*world())
    llm = FakeLLM([good()])
    chat(agent_client(llm), MSG)
    assert llm.diagnose_calls == []                                                                  # 정상 세션에서 로깅 Agent 의 LLM 호출 0회


def test_no_api_modifies_stored_logs(agent_client):
    """#18: 실행 로그 API 는 목록·상세 조회와 삭제만 있다 (수정 API 없음)."""
    client = agent_client(FakeLLM([good()]))
    paths = client.get("/openapi.json").json()["paths"]
    log_methods = {p: set(m) for p, m in paths.items() if p.startswith("/api/logs")}
    assert log_methods and all(methods <= {"get", "delete"} for methods in log_methods.values())


def test_tool_catalog_exposes_name_description_schema_and_kind():
    """#1: Agent 에 넘기는 Tool 목록은 이름·설명·입력 스키마·종류(external/local)를 가진다."""
    catalog = tools.catalog()
    assert all({"name", "kind", "description", "parameters"} <= set(t) for t in catalog)
    assert {t["kind"] for t in catalog} == {"external", "local"}
    assert [t["name"] for t in catalog if t["kind"] == "local"] == ["get_free_busy", "create_calendar_event"]


def test_every_tool_returns_failure_shape_on_bad_input_without_raising():
    """#1: Tool 마다 잘못된 입력은 예외가 아니라 {ok: False, error: {code, message}} 로 돌아온다."""
    bad = {"search_candidates": {"date": "soon"}, "get_show_details": {"show_id": "x"}, "get_show_runtime": {"show_id": "x"}, "get_dawn": {"area": "", "date": "bad", "start": "25:00"},
           "search_places": {"query": ""}, "get_next_sunrise": {"lat": "x", "lon": 0}, "get_night_weather": {"area": "Seoul", "date": "bad", "hour": 99},
           "get_free_busy": {"date": "bad"}, "create_calendar_event": {"raid_id": "x"}}
    assert set(bad) == {t["name"] for t in tools.catalog()}
    for name, args in bad.items():
        res = tools.run_tool(name, **args)
        assert res["ok"] is False and set(res["error"]) == {"code", "message"}, name
