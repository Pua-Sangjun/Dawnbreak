"""대화 맥락 영속화: 조건만 저장하고, 재시작 뒤에도 후속 질문이 이어지며, 소유자·세션별로 분리되고, 만료·삭제된다."""

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.agent import analyzer
from app.agent.memory import ConversationStore
from app.events import bus
from app.main import create_app
from tests.conftest import FakeLLM, analysis, new_session, sign_in
from tests.test_agent import MSG, TODAY, chat, drain, good, world  # noqa: F401


def restart(first, db_path, llm):
    """같은 DB 파일로 서버를 다시 띄우고, 같은 소유자·세션 헤더로 접속하는 새 클라이언트를 돌려준다."""
    bus._subscribers.clear()
    second = TestClient(create_app(str(db_path), llm=llm, sleep=lambda s: None))
    second.headers.update({k: first.headers[k] for k in ("X-Owner-Token", "X-Session-Id")})
    return second


def stored(db_path):
    con = sqlite3.connect(db_path)
    rows = con.execute("SELECT owner_id, session_id, conditions, updated_at FROM agent_context").fetchall()
    con.close()
    return rows


def test_conditions_survive_restart_and_follow_up_works(agent_client, fake_http, tmp_path):
    db = tmp_path / "ctx.db"
    fake_http(*world())
    first = agent_client(FakeLLM([good()]), db_path=str(db))
    assert chat(first, MSG)["result"]["card"]["verdict"] == "SUCCESS"
    drain(first)

    llm = FakeLLM([analysis(start=("02:00", "02:00"))])
    second = restart(first, db, llm)
    state = second.get("/api/chat/history").json()
    assert state["messages"] == []                                                         # 대화 기록은 복원하지 않는다
    assert state["context"] == {"show_query": "Stranger Things", "season": 1, "episodes": [1, 2, 3], "place_query": "Seoul", "date": "2026-11-20", "start": "23:00"}
    run = chat(second, "그럼 02:00 에 시작하면?")
    assert run["status"] == "completed" and run["result"]["card"]["draft"]["start"] == "02:00"
    assert run["result"]["card"]["draft"]["show_id"] == 2993 and run["result"]["card"]["draft"]["episodes"] == [1, 2, 3]
    called = [c["tool"] for c in run["tool_calls"]]
    assert {"search_candidates", "get_show_details", "get_show_runtime", "search_places"} <= set(called)   # 해석 결과는 저장하지 않았으므로 Tool 로 다시 확인한다 (두 묶음은 병렬이라 순서는 보지 않는다)
    assert called.index("search_candidates") < called.index("get_show_details") < called.index("get_show_runtime")


def test_only_validated_conditions_are_stored(agent_client, fake_http, tmp_path):
    db = tmp_path / "ctx.db"
    fake_http(*world())
    client = agent_client(FakeLLM([good()]), db_path=str(db))
    chat(client, MSG + " api_key=sk-ABCDEFGHIJKLMNOPQRSTUVWX")
    drain(client)
    rows = stored(db)
    assert len(rows) == 1
    dump = json.dumps(rows)
    assert "sk-ABCD" not in dump and "starting 23:00" not in dump and "resolved" not in dump and "runtime" not in dump
    assert set(json.loads(rows[0][2])) <= {"show_query", "place_query", "season", "episodes", "date", "start"}


def test_context_is_isolated_by_owner_and_session(agent_client, fake_http, tmp_path):
    db = tmp_path / "ctx.db"
    fake_http(*world())
    client = agent_client(FakeLLM([good()]), db_path=str(db))
    chat(client, MSG)
    drain(client)
    other_session = client.get("/api/chat/history", headers=new_session(client)).json()
    assert other_session["context"] == {} and other_session["messages"] == []
    stranger = TestClient(client.app)
    sign_in(stranger)
    assert stranger.get("/api/chat/history").json()["context"] == {}
    restarted = restart(client, db, FakeLLM([good()]))
    other_after = TestClient(restarted.app)
    sign_in(other_after)
    assert other_after.get("/api/chat/history").json()["context"] == {}                       # 재시작 뒤에도 남의 맥락은 보이지 않는다


def test_tampered_stored_conditions_are_sanitized_on_load(tmp_path):
    db = tmp_path / "ctx.db"
    store = ConversationStore(db_path=str(db))
    store.save("o1", "s1", {"show_query": "A"}, {}, [])
    bad = {"show_query": "  B\x07  ", "season": 0, "episodes": [1, "x"], "date": "2026-13-40", "start": "25:61", "evil": "<script>", "place_query": 7}
    con = sqlite3.connect(db)
    con.execute("UPDATE agent_context SET conditions=?", (json.dumps(bad),))
    con.commit()
    con.close()
    assert ConversationStore(db_path=str(db)).get("o1", "s1")["conditions"] == {"show_query": "B"}
    con = sqlite3.connect(db)
    con.execute("UPDATE agent_context SET conditions='not json{'")
    con.commit()
    con.close()
    assert ConversationStore(db_path=str(db)).get("o1", "s1")["conditions"] == {}              # 깨진 값은 빈 맥락으로 본다


def test_sanitize_accepts_valid_and_rejects_non_dict():
    ok = {"show_query": "Dark", "season": 2, "episodes": [3, 1, 3], "place_query": "Tokyo", "date": "2026-11-21", "start": "22:00"}
    assert analyzer.sanitize_conditions(ok) == {**ok, "episodes": [1, 3]}
    assert analyzer.sanitize_conditions("x") == {} and analyzer.sanitize_conditions(None) == {}


def test_expired_context_is_ignored_and_pruned(tmp_path):
    db = tmp_path / "ctx.db"
    store = ConversationStore(db_path=str(db), ttl_hours=24)
    store.save("o1", "old", {"show_query": "Old"}, {}, [])
    store.save("o1", "new", {"show_query": "New"}, {}, [])
    long_ago = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat(timespec="seconds")
    con = sqlite3.connect(db)
    con.execute("UPDATE agent_context SET updated_at=? WHERE session_id='old'", (long_ago,))
    con.commit()
    con.close()
    fresh = ConversationStore(db_path=str(db), ttl_hours=24)                                   # 시작할 때 만료분을 지운다
    assert [r[1] for r in stored(db)] == ["new"]
    assert fresh.get("o1", "old")["conditions"] == {} and fresh.get("o1", "new")["conditions"] == {"show_query": "New"}
    con = sqlite3.connect(db)
    con.execute("UPDATE agent_context SET updated_at=? WHERE session_id='new'", (long_ago,))
    con.commit()
    con.close()
    assert ConversationStore(db_path=str(db), ttl_hours=24).get("o1", "new")["conditions"] == {}   # 읽을 때도 만료를 확인한다


def test_deleting_history_deletes_persisted_context(agent_client, fake_http, tmp_path):
    db = tmp_path / "ctx.db"
    fake_http(*world())
    client = agent_client(FakeLLM([good()]), db_path=str(db))
    chat(client, MSG)
    drain(client)
    assert client.delete("/api/chat/history").json() == {"cleared": True}
    assert stored(db) == []
    assert restart(client, db, FakeLLM([good()])).get("/api/chat/history").json()["context"] == {}


def test_failed_run_does_not_change_persisted_conditions(agent_client, fake_http, tmp_path):
    db = tmp_path / "ctx.db"
    fake_http(*world())
    client = agent_client(FakeLLM([good(), RuntimeError("boom")]), db_path=str(db))
    chat(client, MSG)
    before = stored(db)[0][2]
    assert chat(client, "다시")["status"] == "failed"
    drain(client)
    assert stored(db)[0][2] == before


def test_memory_only_store_still_works_without_db():
    store = ConversationStore()
    store.save("o", "s", {"show_query": "A"}, {}, [{"role": "user", "text": "hi", "kind": "user", "card": None}])
    assert store.get("o", "s")["conditions"] == {"show_query": "A"} and store.prune() == 0
    assert store.reset("o", "s") is True and store.get("o", "s")["conditions"] == {}
