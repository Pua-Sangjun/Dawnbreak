import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import db
from app.events import bus
from app.main import create_app
from app.tools import PHOTON, SUNRISE
from tests.conftest import RECORDED, meteo, new_session, photon, sign_in, sunrise

SEOUL = {"lat": 37.5667, "lon": 126.9783}
NEW_YORK = {"lat": 40.7127, "lon": -74.006}


def seoul_routes():
    return (photon("Seoul", "photon_seoul"), sunrise("2026-11-20", "sunrise_seoul_1120"))


def raid(**override):
    base = {"title": "Stranger Things S1", "show_id": 2993, "area": "Seoul", "date": "2026-11-20", "start": "23:00",
            "episodes": [{"season": 1, "number": i + 1, "name": f"E{i + 1}", "runtime": r}
                         for i, r in enumerate((49, 56, 52))]}
    base.update(override)
    return base


def hour_raid(start, minutes=60, **extra):
    return raid(start=start, episodes=[{"season": 1, "number": 1, "name": "X", "runtime": minutes}], **extra)


# ---- 저장 → 조회 → 수정 → 삭제 ----

def test_full_crud_flow(client, fake_http):
    fake_http(*seoul_routes())
    h = new_session(client)

    created = client.post("/api/raids", json=raid(), headers=h)
    assert created.status_code == 201
    r = created.json()
    assert r["id"] == 1 and r["title"] == "Stranger Things S1" and r["tz"] == "Asia/Seoul"
    assert (r["analysis"]["verdict"], r["analysis"]["total_runtime_min"]) == ("SUCCESS", 157)
    assert r["analysis"]["finish_at"] == "2026-11-21T01:37:00+09:00" and r["overlaps"] == []
    assert [e["runtime"] for e in r["episodes"]] == [49, 56, 52] and r["show_id"] == 2993
    assert [t["number"] for t in r["analysis"]["timeline"]] == [1, 2, 3]

    assert client.get("/api/raids/1").json()["created_at"] == r["created_at"]
    assert [x["id"] for x in client.get("/api/raids").json()] == [1]

    eight = [{"season": 1, "number": i + 1, "runtime": m} for i, m in enumerate((49, 56, 52, 51, 53, 47, 42, 55))]
    updated = client.put("/api/raids/1", json=raid(start="01:30", episodes=eight, title="  전체 정주행  "), headers=h)
    assert updated.status_code == 200
    u = updated.json()
    assert u["id"] == 1 and u["title"] == "전체 정주행"                      # 앞뒤 공백 제거
    assert (u["analysis"]["verdict"], u["analysis"]["total_runtime_min"]) == ("FAILED", 405)   # 서버가 다시 계산
    assert u["created_at"] == r["created_at"] and u["updated_at"] >= r["created_at"]
    assert client.get("/api/raids/1").json()["analysis"]["verdict"] == "FAILED"

    assert client.delete("/api/raids/1", headers=h).status_code == 204
    assert client.get("/api/raids/1").status_code == 404
    assert client.get("/api/raids").json() == []

    log = client.get(f"/api/logs/{h['X-Session-Id']}").json()["events"]
    assert [e["event"] for e in log if e["source"] == "raid"] == ["raid.created", "raid.updated", "raid.deleted"]


def test_failed_raid_is_still_saved(client, fake_http):
    fake_http(*seoul_routes())
    r = client.post("/api/raids", json=raid(episodes=[{"runtime": 60}] * 10))
    assert r.status_code == 201 and r.json()["analysis"]["verdict"] == "FAILED"


def test_missing_runtime_is_stored_as_is_not_invented(client, fake_http):
    fake_http(*seoul_routes())
    body = raid(episodes=[{"number": 1, "runtime": 50}, {"number": 2, "runtime": None}])
    r = client.post("/api/raids", json=body).json()
    assert r["episodes"][1]["runtime"] is None                           # 저장된 원본에 값을 채우지 않는다
    assert r["analysis"]["total_runtime_min"] == 50 and r["analysis"]["warnings"] == ["EPISODES_EXCLUDED"]


def test_invalid_requests_store_nothing(client, fake_http):
    fake_http(*seoul_routes(), photon("Longyearbyen", "photon_svalbard"), sunrise("2026-12-21", "sunrise_svalbard_1221"))
    no_start = raid(); del no_start["start"]
    assert client.post("/api/raids", json=no_start).status_code == 422
    assert client.post("/api/raids", json=raid(title="   ")).status_code == 422
    assert client.post("/api/raids", json=raid(start="25:00")).status_code == 422
    assert client.post("/api/raids", json=raid(episodes=[])).json()["detail"]["code"] == "NO_EPISODES"
    polar = client.post("/api/raids", json=raid(area="Longyearbyen", date="2026-12-21"))
    assert (polar.status_code, polar.json()["detail"]["code"]) == (422, "NO_SUNRISE")
    assert client.get("/api/raids").json() == []


def test_not_found_cases(client, fake_http):
    fake_http(*seoul_routes())
    assert client.get("/api/raids/99").status_code == 404
    assert client.put("/api/raids/99", json=raid()).status_code == 404
    assert client.delete("/api/raids/99").status_code == 404
    assert client.get("/api/raids/abc").status_code == 422


# ---- 겹침 (F3015) ----

def test_overlaps_are_reported_but_never_block_saving(client, fake_http):
    fake_http(*seoul_routes())
    a = client.post("/api/raids", json=hour_raid("10:00")).json()          # 10:00–11:00
    b = client.post("/api/raids", json=hour_raid("11:00")).json()          # 11:00–12:00 : 맞닿기만 한다
    assert a["overlaps"] == [] and b["overlaps"] == []
    c = client.post("/api/raids", json=hour_raid("10:30"))                 # 10:30–11:30 : 둘 다와 겹친다
    assert c.status_code == 201
    assert sorted(o["id"] for o in c.json()["overlaps"]) == [a["id"], b["id"]]

    by_id = {x["id"]: x["overlap_ids"] for x in client.get("/api/raids").json()}
    assert by_id == {a["id"]: [3], b["id"]: [3], 3: sorted([a["id"], b["id"]])}

    moved = client.put("/api/raids/3", json=hour_raid("13:00")).json()     # 자기 자신은 겹침에서 제외
    assert moved["overlaps"] == []
    assert all(x["overlap_ids"] == [] for x in client.get("/api/raids").json())


def test_overlap_uses_utc_instants_across_time_zones(client, fake_http):
    seoul = (lambda u, p: u == SUNRISE and p["date_start"] == "2026-11-20" and p["lng"] > 0, RECORDED["sunrise_seoul_1120"])
    new_york = (lambda u, p: u == SUNRISE and p["date_start"] == "2026-11-20" and p["lng"] < 0, RECORDED["sunrise_ny_1120"])
    fake_http(seoul, new_york)
    a = client.post("/api/raids", json=raid(**SEOUL)).json()               # 서울 23:00–01:37 KST = 14:00Z–16:37Z
    b = client.post("/api/raids", json=hour_raid("11:00", area="New York", **NEW_YORK))   # 11:00 EST = 16:00Z–17:00Z
    assert [o["id"] for o in b.json()["overlaps"]] == [a["id"]]            # 벽시계로는 전혀 다른 시각이지만 순간이 겹친다
    c = client.post("/api/raids", json=hour_raid("11:40", area="New York", **NEW_YORK))    # 16:40Z–17:40Z
    assert [o["id"] for o in c.json()["overlaps"]] == [b.json()["id"]]     # a(16:37Z 종료)와는 겹치지 않는다


# ---- 좌표 재사용 (Photon 호출 최소화) ----

def test_known_coordinates_skip_geocoding(client, fake_http):
    fake = fake_http(sunrise("2026-11-20", "sunrise_seoul_1120"))        # Photon 경로를 일부러 등록하지 않았다
    r = client.post("/api/raids", json=raid(**SEOUL))
    assert r.status_code == 201 and r.json()["lat"] == SEOUL["lat"]
    judged = client.post("/api/raid/judge", json={k: v for k, v in raid(**SEOUL).items() if k not in ("title", "show_id")})
    assert judged.status_code == 200 and judged.json()["place"]["resolved_name"] == "Seoul"
    assert not any(url == PHOTON for url, _ in fake.calls)


def test_without_coordinates_geocoding_is_used(client, fake_http):
    fake = fake_http(*seoul_routes())
    assert client.post("/api/raids", json=raid()).status_code == 201
    assert any(url == PHOTON for url, _ in fake.calls)


def test_coordinate_validation(client, fake_http):
    fake_http(*seoul_routes())
    assert client.post("/api/raids", json=raid(lat=91, lon=0)).status_code == 422
    assert client.post("/api/raids", json=raid(lat=0, lon=181)).status_code == 422


def test_places_endpoint_prefers_cities(client, fake_http):
    fake_http(photon("New York", "photon_newyork"))
    places = client.get("/api/places", params={"q": "New York"}).json()["places"]
    assert places[0]["kind"] == "city" and places[1]["kind"] == "state"
    assert all(set(p) >= {"name", "lat", "lon", "country"} for p in places)
    assert client.get("/api/places", params={"q": ""}).status_code == 422


def test_places_empty_and_failure(client, fake_http):
    fake_http((lambda u, p: u == PHOTON, {"features": []}))
    assert client.get("/api/places", params={"q": "zz"}).status_code == 404
    fake_http((lambda u, p: u == PHOTON, {"_status": 500}))
    assert client.get("/api/places", params={"q": "zz"}).status_code == 502


def test_next_sunrise_endpoint(client, fake_http):
    # 합성 데이터: 실제 '지금'에 의존하지 않도록 먼 미래의 일출을 돌려주는 응답
    future = {"tzid": "Asia/Seoul", "days": [{"date": "2099-01-01", "sunrise": "2099-01-01T07:00:00+09:00", "sunset": None}]}
    fake_http((lambda u, p: u == SUNRISE, future))
    r = client.get("/api/sunrise/next", params=SEOUL).json()
    assert r["sunrise_at"] == "2099-01-01T07:00:00+09:00" and r["tz"] == "Asia/Seoul"
    assert client.get("/api/sunrise/next", params={"lat": 100, "lon": 0}).status_code == 422


def test_weather_by_coordinates(client, fake_http):
    fake = fake_http(meteo(RECORDED["meteo_seoul_1121"]))
    r = client.get("/api/weather", params={"area": "Seoul", "date": "2026-11-21", "hour": 23, **SEOUL})
    assert r.status_code == 200 and r.json()["condition"] == "맑음"
    assert not any(url == PHOTON for url, _ in fake.calls)


# ---- 영속성 · 안전 ----

def test_raids_survive_restart_with_a_file_db(tmp_path, fake_http):
    path = str(tmp_path / "dawnbreak.db")
    fake_http(*seoul_routes())
    bus._subscribers.clear()
    first = TestClient(create_app(path))
    issued = sign_in(first)
    first.post("/api/raids", json=raid())
    bus._subscribers.clear()
    # 서버를 다시 띄우고 같은 토큰으로 접속한다 — Raid 와 소유자 모두 재시작을 넘어 유지된다
    again = {"X-Owner-Token": issued["owner_token"], "X-Session-Id": issued["session_id"]}
    second = TestClient(create_app(path), headers=again)
    assert [r["title"] for r in second.get("/api/raids").json()] == ["Stranger Things S1"]
    bus._subscribers.clear()

def test_tests_never_use_the_real_database():
    assert db.DB_PATH == ":memory:"


def test_log_write_failure_does_not_affect_judging(fake_http):
    fake_http(*seoul_routes())
    bus._subscribers.clear()
    app = create_app(":memory:")
    app.state.logging_agent._db.close()                          # 로그 DB 쓰기를 일부러 실패시킨다
    with pytest.raises(sqlite3.ProgrammingError):
        app.state.logging_agent.on_event({"session_id": "s", "request_id": "r", "ts": "t", "level": "INFO", "source": "",
                                          "event": "e", "message": "", "duration_ms": None, "payload": {}})
    client = TestClient(app)
    sign_in(client)
    body = {k: v for k, v in raid().items() if k not in ("title", "show_id")}
    assert client.post("/api/raid/judge", json=body).status_code == 200      # 판정은 그대로
    assert client.post("/api/raids", json=raid()).status_code == 201         # Raid 저장도 (로그와 저장소 연결은 별개)
    bus._subscribers.clear()


def test_raid_store_write_failure_returns_a_generic_error(fake_http):
    fake_http(*seoul_routes())
    bus._subscribers.clear()
    app = create_app(":memory:")
    app.state.raid_store._db.close()
    failing = TestClient(app, raise_server_exceptions=False)
    sign_in(failing)
    r = failing.post("/api/raids", json=raid())
    assert r.status_code == 500 and "sqlite" not in r.text.lower() and "ProgrammingError" not in r.text
    bus._subscribers.clear()
