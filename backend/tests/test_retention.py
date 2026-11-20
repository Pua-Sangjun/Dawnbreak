"""로그 보관 정책: 30일·5만 건(기본), 설정 변경, 경계값, Raid 데이터 보호. 모두 임시/메모리 DB 로만 실행한다."""

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import logging_agent as la
from app.events import bus
from app.logging_agent import LoggingAgent
from app.main import create_app
from tests.conftest import photon, sign_in, sunrise

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc)


def stamp(dt):
    return dt.isoformat(timespec="milliseconds")


def event(ts, n=0, owner="o-1"):
    return {"session_id": "s-1", "owner_id": owner, "request_id": "r", "ts": stamp(ts), "level": "INFO", "source": "x",
            "event": "e", "message": f"m{n}", "duration_ms": None, "payload": {"n": n}}


def fill(agent, timestamps):
    for n, ts in enumerate(timestamps):
        agent.on_event(event(ts, n))


def messages(agent):
    return [r[0] for r in agent._db.execute("SELECT message FROM events ORDER BY id")]


# ---- 보관 기간 (기본 30일) ----

def test_defaults_are_30_days_and_50000_events(monkeypatch):
    for name in ("DAWNBREAK_LOG_RETENTION_DAYS", "DAWNBREAK_LOG_MAX_EVENTS"):
        monkeypatch.delenv(name, raising=False)
    agent = LoggingAgent(":memory:")
    assert (agent.retention_days, agent.max_events) == (30, 50_000)


def test_age_boundary_is_exact():
    agent = LoggingAgent(":memory:", max_events=1000)
    cutoff = NOW - timedelta(days=30)
    fill(agent, [cutoff - timedelta(milliseconds=1), cutoff, cutoff + timedelta(milliseconds=1), NOW])
    result = agent.prune(now=NOW)
    assert messages(agent) == ["m1", "m2", "m3"]                 # 정확히 30일 된 이벤트는 남기고, 1ms 더 오래된 것만 지운다
    assert (result["deleted_by_age"], result["deleted_by_count"], result["remaining"]) == (1, 0, 3)
    assert result["cutoff"] == stamp(cutoff)


def test_nothing_is_deleted_when_everything_is_recent():
    agent = LoggingAgent(":memory:")
    fill(agent, [NOW - timedelta(days=d) for d in (0, 1, 29)])
    assert agent.prune(now=NOW)["remaining"] == 3 and len(messages(agent)) == 3


# ---- 최대 건수 (기본 5만) ----

def test_count_boundary_keeps_exactly_the_maximum():
    agent = LoggingAgent(":memory:", max_events=5)
    fill(agent, [NOW - timedelta(minutes=10 - n) for n in range(5)])
    assert agent.prune(now=NOW)["deleted_by_count"] == 0         # 정확히 최대 건수면 지우지 않는다
    assert len(messages(agent)) == 5


def test_one_over_the_maximum_deletes_the_oldest_first():
    agent = LoggingAgent(":memory:", max_events=5)
    fill(agent, [NOW - timedelta(minutes=10 - n) for n in range(6)])
    result = agent.prune(now=NOW)
    assert messages(agent) == ["m1", "m2", "m3", "m4", "m5"]      # 가장 오래된 m0 만 사라진다
    assert (result["deleted_by_count"], result["remaining"]) == (1, 5)


def test_age_and_count_limits_apply_together():
    agent = LoggingAgent(":memory:", max_events=3)
    old = NOW - timedelta(days=45)
    fill(agent, [old, old] + [NOW - timedelta(minutes=10 - n) for n in range(5)])
    result = agent.prune(now=NOW)
    assert (result["deleted_by_age"], result["deleted_by_count"], result["remaining"]) == (2, 2, 3)
    assert messages(agent) == ["m4", "m5", "m6"]


# ---- 설정 변경 ----

def test_limits_can_be_changed_by_environment(monkeypatch):
    monkeypatch.setenv("DAWNBREAK_LOG_RETENTION_DAYS", "7")
    monkeypatch.setenv("DAWNBREAK_LOG_MAX_EVENTS", "500")
    agent = LoggingAgent(":memory:")
    assert (agent.retention_days, agent.max_events) == (7, 500)
    fill(agent, [NOW - timedelta(days=8), NOW])
    assert agent.prune(now=NOW)["deleted_by_age"] == 1


@pytest.mark.parametrize("days,maximum", [("abc", "xyz"), ("0", "99"), ("-5", "-1"), ("", "")])
def test_invalid_settings_fall_back_to_the_defaults(monkeypatch, days, maximum):
    monkeypatch.setenv("DAWNBREAK_LOG_RETENTION_DAYS", days)
    monkeypatch.setenv("DAWNBREAK_LOG_MAX_EVENTS", maximum)
    agent = LoggingAgent(":memory:")
    assert (agent.retention_days, agent.max_events) == (30, 50_000)   # 잘못된 값 때문에 보관이 꺼지거나 전부 지워지지 않는다


# ---- 자동 실행 ----

def test_pruning_runs_periodically_while_writing(monkeypatch):
    monkeypatch.setattr(la, "PRUNE_EVERY", 4)
    agent = LoggingAgent(":memory:", max_events=3)
    fill(agent, [datetime.now(timezone.utc)] * 3)
    assert len(messages(agent)) == 3 and agent.last_prune is None
    agent.on_event(event(datetime.now(timezone.utc), 3))           # 4번째 쓰기에서 정리가 돈다
    assert messages(agent) == ["m1", "m2", "m3"] and agent.last_prune["deleted_by_count"] == 1


def test_startup_applies_the_policy_to_an_existing_database(tmp_path, monkeypatch):
    path = tmp_path / "existing.db"
    monkeypatch.setenv("DAWNBREAK_LOG_RETENTION_DAYS", "30")
    seed = LoggingAgent(str(path))
    now = datetime.now(timezone.utc)
    fill(seed, [now - timedelta(days=90), now - timedelta(days=2)])
    bus._subscribers.clear()
    app = create_app(str(path))                                    # 서버가 시작될 때 한 번 정리한다
    assert app.state.logging_agent.stats()["events"] == 1 and path.exists()
    assert app.state.logging_agent.last_prune["deleted_by_age"] == 1
    bus._subscribers.clear()


# ---- Raid 데이터와 DB 파일은 건드리지 않는다 ----

def test_pruning_never_touches_raids_or_the_database_file(tmp_path, fake_http):
    path = tmp_path / "keep.db"
    fake_http(photon("Seoul", "photon_seoul"), sunrise("2026-11-20", "sunrise_seoul_1120"))
    bus._subscribers.clear()
    app = create_app(str(path))
    client = TestClient(app)
    sign_in(client)
    body = {"title": "keep me", "area": "Seoul", "date": "2026-11-20", "start": "23:00", "episodes": [{"runtime": 49}]}
    assert client.post("/api/raids", json=body).status_code == 201

    agent = app.state.logging_agent
    fill(agent, [NOW - timedelta(days=100)] * 20)
    result = agent.prune(now=NOW, max_events=1)                    # 모든 이벤트를 지우는 극단적 설정
    assert result["remaining"] == 1
    assert [r["title"] for r in client.get("/api/raids").json()] == ["keep me"]      # Raid 는 그대로
    assert path.exists()
    bus._subscribers.clear()


def test_session_rows_can_be_pruned_without_touching_owners():
    from app.session_store import SessionStore
    store = SessionStore(":memory:")
    owner, token = store.create_owner()
    sid = store.issue_session(owner)
    assert store.prune("0000-01-01") == 0 and store.owns(owner, sid)          # 오래되지 않았으면 그대로
    assert store.prune("9999-01-01") == 1 and not store.owns(owner, sid)      # 오래 쓰지 않은 세션 행만 지운다
    assert store.owner_for(token) == owner                                    # 소유자(토큰)는 남는다


# ---- 이전 버전 DB 이어 쓰기 ----

def test_old_database_without_owner_column_is_upgraded_not_replaced(tmp_path):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT NOT NULL, request_id TEXT,
        ts TEXT NOT NULL, level TEXT NOT NULL, source TEXT, event TEXT NOT NULL, message TEXT, duration_ms INTEGER, payload TEXT)""")
    db.execute("INSERT INTO events(session_id, request_id, ts, level, source, event, message, payload) VALUES('s-old','r',?,?,?,?,?,?)",
               (stamp(NOW), "INFO", "x", "e", "old row", "{}"))
    db.commit()
    db.close()
    agent = LoggingAgent(str(path))
    assert agent.sessions() and agent.session("s-old")[0]["message"] == "old row"   # 기존 기록이 그대로 남는다
    assert agent.sessions(owner_id="o-any") == []                                     # 소유자 없는 옛 기록은 어떤 소유자에게도 보이지 않는다
    agent.on_event(event(NOW, 1))                                                     # 새 열에 쓸 수 있다
    assert len(agent.session("s-1", owner_id="o-1")) == 1
