"""서버 발급 세션 · 소유자 검증 · 타 소유자 접근 차단.

위협 모델: 같은 브라우저를 쓰는 사용자(소유자)와, 다른 웹사이트·다른 소유자의 요청.
막지 못하는 것(같은 PC 의 다른 프로세스가 스스로 소유자를 발급받는 경우)은 docs 에 한계로 적혀 있다.
"""

import pytest
from fastapi.testclient import TestClient

from app.events import bus
from app.main import create_app
from tests.conftest import photon, sign_in, sunrise

BODY = {"episodes": [{"runtime": 49}], "area": "Seoul", "date": "2026-11-20", "start": "23:00"}


def seoul():
    return photon("Seoul", "photon_seoul"), sunrise("2026-11-20", "sunrise_seoul_1120")


@pytest.fixture
def app():
    bus._subscribers.clear()
    yield create_app(":memory:")
    bus._subscribers.clear()


@pytest.fixture
def alice(app):
    c = TestClient(app)
    sign_in(c)
    return c


@pytest.fixture
def bob(app):
    c = TestClient(app)
    sign_in(c)
    return c


def anonymous(app):
    return TestClient(app)  # 토큰도 세션도 없는 호출 (다른 웹사이트·curl)


def own_ids(c):
    return [s["session_id"] for s in c.get("/api/logs").json()]


# ---- 발급 ----

def test_first_visit_gets_an_owner_token_once(app):
    c = TestClient(app)
    first = c.post("/api/session")
    assert first.headers["cache-control"] == "no-store"
    data = first.json()
    assert data["owner_token"] and len(data["owner_token"]) >= 32 and data["session_id"].startswith("s-") and data["reused"] is False

    again = c.post("/api/session", headers={"X-Owner-Token": data["owner_token"]}).json()
    assert again["owner_token"] is None                 # 토큰은 처음 한 번만 내려간다
    assert again["session_id"] != data["session_id"]    # 세션 id 를 보내지 않으면 새 세션


def test_owned_session_id_is_reused_across_reloads(app):
    c = TestClient(app)
    first = c.post("/api/session").json()
    headers = {"X-Owner-Token": first["owner_token"], "X-Session-Id": first["session_id"]}
    second = c.post("/api/session", headers=headers).json()
    assert second["session_id"] == first["session_id"] and second["reused"] is True


def test_unknown_or_foreign_session_id_is_not_reused(app, alice, bob):
    owned_by_alice = alice.headers["X-Session-Id"]
    issued = bob.post("/api/session", headers={"X-Session-Id": owned_by_alice}).json()
    assert issued["session_id"] != owned_by_alice and issued["reused"] is False        # 남의 세션 id 로 이어 붙을 수 없다
    assert bob.post("/api/session", headers={"X-Session-Id": "s-made-up"}).json()["reused"] is False


def test_stale_owner_token_gets_a_new_owner(app):
    issued = TestClient(app).post("/api/session", headers={"X-Owner-Token": "x" * 40}).json()
    assert issued["owner_token"] and issued["reused"] is False   # 서버가 모르는 토큰(DB 초기화 등)이면 새로 발급


def test_only_a_hash_of_the_token_is_stored(app, alice):
    token = alice.headers["X-Owner-Token"]
    rows = app.state.session_store._db.execute("SELECT id, token_hash FROM owners").fetchall()
    assert all(token not in (r["id"], r["token_hash"]) for r in rows) and len(rows[0]["token_hash"]) == 64


# ---- 보호되는 API ----

PROTECTED = [("get", "/api/raids"), ("post", "/api/raids"), ("get", "/api/raids/1"), ("put", "/api/raids/1"),
             ("delete", "/api/raids/1"), ("get", "/api/logs"), ("get", "/api/logs/s-x"), ("delete", "/api/logs/s-x"),
             ("get", "/api/monitor/summary")]


@pytest.mark.parametrize("method,path", PROTECTED)
def test_protected_endpoints_reject_missing_or_wrong_tokens(app, method, path):
    kwargs = {"json": {}} if method in ("post", "put") else {}
    for headers in ({}, {"X-Owner-Token": "not-a-real-token"}, {"X-Owner-Token": "a" * 5000}, {"X-Session-Id": "s-x"}):
        r = getattr(TestClient(app), method)(path, headers=headers, **kwargs)
        assert r.status_code == 401, (method, path, headers)
        assert r.json()["detail"]["code"] == "UNAUTHORIZED"


def test_public_endpoints_need_no_token(app, fake_http):
    fake_http(*seoul())
    c = anonymous(app)
    assert c.get("/api/health").status_code == 200
    assert c.post("/api/raid/judge", json=BODY).status_code == 200
    assert c.post("/api/session").status_code == 200


# ---- 타 소유자 접근 차단 ----

def test_another_owner_cannot_read_or_delete_my_logs(alice, bob, fake_http):
    fake_http(*seoul())
    mine = {"X-Session-Id": alice.post("/api/session", headers={"X-Session-Id": ""}).json()["session_id"]}
    alice.post("/api/raid/judge", json=BODY, headers=mine)
    sid = mine["X-Session-Id"]
    assert sid in own_ids(alice)

    assert own_ids(bob) == []                                          # 목록에 보이지 않는다
    assert bob.get(f"/api/logs/{sid}").status_code == 404              # 존재 여부도 알려주지 않는다 (403 이 아니라 404)
    assert bob.delete(f"/api/logs/{sid}").status_code == 404
    assert alice.get(f"/api/logs/{sid}").status_code == 200            # 삭제 시도는 효과가 없었다


def test_forged_session_id_cannot_inject_events_into_another_owners_session(alice, bob, fake_http):
    fake_http(*seoul())
    sid = alice.headers["X-Session-Id"]
    alice.post("/api/raid/judge", json=BODY)
    before = len(alice.get(f"/api/logs/{sid}").json()["events"])

    bob.post("/api/raid/judge", json=BODY, headers={"X-Session-Id": sid})      # bob 이 alice 의 세션 id 를 도용
    assert len(alice.get(f"/api/logs/{sid}").json()["events"]) == before        # alice 세션은 그대로
    assert own_ids(bob) and sid not in own_ids(bob)                             # bob 의 이벤트는 bob 의 새 세션으로 들어갔다


def test_anonymous_calls_are_recorded_but_belong_to_nobody(app, alice, bob, fake_http):
    fake_http(*seoul())
    assert anonymous(app).post("/api/raid/judge", json=BODY).status_code == 200
    assert own_ids(alice) == [] and own_ids(bob) == []                  # 소유자 없는 기록은 어떤 소유자에게도 보이지 않는다
    stored = app.state.logging_agent._db.execute("SELECT session_id, owner_id FROM events").fetchall()
    assert stored and all(r["owner_id"] is None and r["session_id"].startswith("anon-") for r in stored)


def test_owner_context_does_not_leak_between_requests(app, alice, fake_http):
    fake_http(*seoul())
    alice.post("/api/raid/judge", json=BODY)
    anonymous(app).post("/api/raid/judge", json=BODY)                   # 직후의 익명 호출이 alice 로 기록되면 안 된다
    owners = [r["owner_id"] for r in app.state.logging_agent._db.execute("SELECT owner_id FROM events ORDER BY id")]
    assert owners[:2] == [owners[0]] * 2 and owners[0] is not None and owners[-1] is None


@pytest.mark.parametrize("claimed", ["' OR 1=1 --", "../../etc/passwd", "s-" + "a" * 100, b"sess\xe9\xff", "a b"])
def test_malformed_session_ids_are_ignored(alice, fake_http, claimed):
    fake_http(*seoul())
    r = alice.post("/api/raid/judge", json=BODY, headers={"X-Session-Id": claimed})
    assert r.status_code == 200
    ids = own_ids(alice)
    shown = claimed.decode("latin-1") if isinstance(claimed, bytes) else claimed
    assert ids and shown not in ids


def test_raids_are_shared_data_for_any_valid_owner(alice, bob, fake_http):
    # 결정: Raid 는 소유자별로 나누지 않는 단일 사용자 데이터다. 소유자 토큰은 '다른 사이트의 호출'을 막는 용도다.
    fake_http(*seoul())
    raid = {"title": "t", **BODY}
    assert alice.post("/api/raids", json=raid).status_code == 201
    assert [r["title"] for r in bob.get("/api/raids").json()] == ["t"]


def test_tokens_never_reach_the_logs(app, alice, fake_http):
    fake_http(*seoul())
    alice.post("/api/raid/judge", json=BODY)
    alice.get("/api/raids")
    token = alice.headers["X-Owner-Token"]
    hits = app.state.logging_agent._db.execute(
        "SELECT COUNT(*) FROM events WHERE message LIKE ? OR payload LIKE ? OR source LIKE ?",
        (f"%{token}%", f"%{token}%", f"%{token}%")).fetchone()[0]
    assert hits == 0
