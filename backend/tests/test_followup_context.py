"""후속 질문: ANALYZE 는 검증된 이전 조건을 함께 받고, 이번 메시지에서 바뀐 조건만 받아들인다 (그럼 02:00에 시작하면 어때? 가 unsupported 로 분류되던 문제)."""

from app.agent import analyzer
from app.agent.graph import invalidate
from tests.conftest import FakeLLM, analysis
from tests.test_agent import MSG, chat, drain, good, world
from tests.test_context import restart

FOLLOWUP = "그럼 02:00에 시작하면 어때?"


def analyzed(events, run):
    """이 실행의 ANALYZE 이벤트(의도·채택한 슬롯·버린 슬롯)."""
    return [e["payload"] for e in events if e["event"] == "agent.analyze" and e["payload"].get("run_id") == run["id"]][-1]


KEYS = {"show_query", "season", "episodes", "place_query", "date", "start"}


def test_analyze_receives_validated_previous_conditions(agent_client, fake_http):
    fake_http(*world())
    llm = FakeLLM([good(), analysis(start=("02:00", "02:00"))])
    client = agent_client(llm)
    chat(client, MSG)
    chat(client, FOLLOWUP)
    assert llm.contexts[0]["previous"] == {}                                                        # 첫 질문에는 이전 조건이 없다
    prev = llm.contexts[1]["previous"]
    assert set(prev) == KEYS and prev["show_query"] == "Stranger Things" and prev["start"] == "23:00"
    assert "locked" not in prev                                                                     # 내부 상태는 넘기지 않는다


def test_standalone_time_question_has_insufficient_context_and_asks(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([analysis(start=("02:00", "02:00"))])), FOLLOWUP)
    assert run["status"] == "needs_input" and run["tool_calls"] == []
    assert run["result"]["card"]["missing"] == ["show_query", "place_query", "date"]                  # 이전 조건이 없으니 부족한 것을 되묻는다


def test_follow_up_with_context_changes_only_the_time(agent_client, fake_http, events):
    fake_http(*world())
    client = agent_client(FakeLLM([good(), analysis(start=("02:00", "02:00"))]))
    chat(client, MSG)
    run = chat(client, FOLLOWUP)
    draft = run["result"]["card"]["draft"]
    assert run["status"] == "completed" and draft["start"] == "02:00"
    assert draft["show_id"] == 2993 and draft["episodes"] == [1, 2, 3] and draft["date"] == "2026-11-20"   # 바뀌지 않은 조건은 그대로 유지된다
    assert analyzed(events, run)["slots"] == ["start"]                                                      # 이번 메시지에서 뽑은 것은 시작 시각뿐


def test_unsupported_request_with_a_time_does_not_contaminate_conditions(agent_client, fake_http, events):
    fake_http(*world())
    client = agent_client(FakeLLM([good(), analysis("unsupported", start=("02:00", "02:00"))]))
    chat(client, MSG)
    run = chat(client, "02:00에 시작하는 영화 추천해 줘")
    assert run["result"]["kind"] == "info" and analyzed(events, run)["dropped"] == [{"slot": "start", "reason": "intent_not_actionable"}]
    assert client.get("/api/chat/history").json()["context"]["start"] == "23:00"


def test_llm_cannot_add_conditions_the_message_does_not_contain(agent_client, fake_http, events):
    fake_http(*world())
    # LLM 이 이전 값을 다시 채우거나 근거 없는 날짜를 넣어도, 이번 메시지에 인용구가 없으면 받아들이지 않는다
    sneaky = analysis(start=("02:00", "02:00"))
    sneaky.update(date="2026-12-24", show_query="Dark", place_query="Busan")
    client = agent_client(FakeLLM([good(), sneaky]))
    chat(client, MSG)
    run = chat(client, FOLLOWUP)
    assert {d["slot"] for d in analyzed(events, run)["dropped"]} == {"date", "show_query", "place_query"}
    ctx = client.get("/api/chat/history").json()["context"]
    assert ctx["date"] == "2026-11-20" and ctx["show_query"] == "Stranger Things" and ctx["place_query"] == "Seoul" and ctx["start"] == "02:00"


def test_ambiguous_time_asks_instead_of_guessing(agent_client, fake_http):
    fake_http(*world())
    client = agent_client(FakeLLM([good(), analysis(start=("02:00", "2시"))]))
    chat(client, MSG)
    run = chat(client, "그럼 2시에 시작하면?")
    assert run["status"] == "needs_input" and run["result"]["card"]["missing"] == ["start"] and "오전인지 오후인지" in run["result"]["text"]
    assert run["tool_calls"] == [] and client.get("/api/chat/history").json()["context"]["start"] == "23:00"   # 되묻는 동안 조건은 바뀌지 않는다


def test_time_with_a_period_word_or_colon_is_not_ambiguous():
    for quote, value in (("오전 2시", "02:00"), ("새벽 2시", "02:00"), ("밤 11시", "23:00"), ("02:00", "02:00"), ("14시", "14:00"), ("오후 2시", "14:00")):
        out = analyzer.validate_analysis(analysis(start=(value, quote)), quote, __import__("datetime").date(2026, 11, 20))
        assert out["slots"].get("start") == value, quote


def test_switching_to_another_show_does_not_carry_old_episode_conditions():
    previous = {"show_query": "Stranger Things", "season": 1, "episodes": [1, 2, 3], "place_query": "Seoul", "date": "2026-11-20", "start": "23:00"}
    merged = analyzer.merge_conditions(previous, {"show_query": "Dark"})
    assert merged == {"show_query": "Dark", "place_query": "Seoul", "date": "2026-11-20", "start": "23:00"}   # 이전 작품의 시즌·회차는 버리고 나머지는 유지
    resolved = invalidate(previous, merged, {"show": {"id": 2993}, "episodes": {"season": 1}, "selected": [1], "place": {"name": "Seoul"}, "weather": {}})
    assert "show" not in resolved and "selected" not in resolved


def test_follow_up_works_with_context_restored_after_restart(agent_client, fake_http, tmp_path):
    db = tmp_path / "ctx.db"
    fake_http(*world())
    first = agent_client(FakeLLM([good()]), db_path=str(db))
    chat(first, MSG)
    drain(first)
    llm = FakeLLM([analysis(start=("02:00", "02:00"))])
    second = restart(first, db, llm)
    run = chat(second, FOLLOWUP)
    assert llm.contexts[0]["previous"]["show_query"] == "Stranger Things" and llm.contexts[0]["previous"]["start"] == "23:00"   # 복원된 조건이 ANALYZE 로 전달된다
    assert run["status"] == "completed" and run["result"]["card"]["draft"]["start"] == "02:00"


def test_locked_conditions_persist_and_survive_sanitize(agent_client, fake_http):
    assert analyzer.sanitize_conditions({"start": "02:00", "locked": ["start", "evil", "episodes"]})["locked"] == ["start", "episodes"]
    assert "locked" not in analyzer.sanitize_conditions({"locked": ["evil"]})
    merged = analyzer.merge_conditions({"locked": ["start"]}, {"locked": ["episodes"]})
    assert merged["locked"] == ["start", "episodes"]


def test_lock_detection_needs_a_lock_word_next_to_the_condition():
    detect = analyzer.detect_locks
    assert detect("반드시 02:00에 시작해야 해") == ["start"]
    assert detect("시작은 02:00 무조건이야") == ["start"]
    assert detect("시즌 1 전체를 꼭 봐야 해") == ["episodes"]
    assert detect("반드시 새벽 2시에 시작하고 전체를 다 볼 거야") == ["start", "episodes"]
    assert detect("내일 서울에서 Stranger Things 시즌 1 전체를 새벽 2시에 시작하면 일출 전에 끝날까?") == []   # 잠금 표현이 없으면 잠그지 않는다
    assert detect("꼭 서울이어야 해, 02:00에 시작하면 어때?") == []                                        # 잠금 표현이 다른 조건(도시)에 붙어 있다
    out = analyzer.validate_analysis(analysis(), "반드시 02:00 에 시작", __import__("datetime").date(2026, 11, 20))
    assert out["slots"]["locked"] == ["start"]
