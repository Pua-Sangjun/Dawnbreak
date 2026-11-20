from app.events import bus
from app.logging_agent import LoggingAgent
from tests.conftest import RECORDED, meteo, new_session, photon, sunrise, tvmaze


def seoul_routes():
    return (photon("Seoul", "photon_seoul"), sunrise("2026-11-20", "sunrise_seoul_1120"),
            meteo(RECORDED["meteo_seoul_1121"]))


def body(**override):
    base = {"episodes": [{"runtime": 49}, {"runtime": 56}, {"runtime": 52}], "area": "Seoul",
            "date": "2026-11-20", "start": "23:00"}
    base.update(override)
    return base


def judge(client, **override):
    return client.post("/api/raid/judge", json=body(**override))


# ---- 레이드 판정 ----

def test_judge_success_full_path(client, fake_http):
    fake_http(*seoul_routes())
    r = judge(client)
    assert r.status_code == 200
    j = r.json()
    assert (j["verdict"], j["total_runtime_min"], j["buffer_min"]) == ("SUCCESS", 157, 340)
    assert j["finish_at"] == "2026-11-21T01:37:00+09:00" and j["sunrise_at"] == "2026-11-21T07:17:38+09:00"
    assert j["place"]["tz"] == "Asia/Seoul" and j["warnings"] == [] and j["start_provided"] is True


def test_judge_caution_and_failed(client, fake_http):
    fake_http(*seoul_routes())
    # 23:00 → 07:17:38 은 497분 38초. 487분이면 10분 남는다 → CAUTION
    assert judge(client, episodes=[{"runtime": 487}]).json()["verdict"] == "CAUTION"
    failed = judge(client, episodes=[{"runtime": 60}] * 10).json()
    assert failed["verdict"] == "FAILED" and failed["buffer_min"] < 0


def test_judge_without_start_returns_latest_start(client, fake_http):
    fake_http(*seoul_routes())
    j = judge(client, start=None).json()
    assert j["verdict"] is None and j["start_provided"] is False and j["finish_at"] is None
    assert j["latest_start_at"] == "2026-11-21T04:40:38+09:00"


def test_judge_recalculates_when_episodes_change(client, fake_http):
    fake_http(*seoul_routes())
    few = judge(client, episodes=[{"runtime": 50}]).json()
    many = judge(client, episodes=[{"runtime": 50}] * 12).json()
    assert few["verdict"] == "SUCCESS" and many["verdict"] == "FAILED"
    assert many["total_runtime_min"] == 600


def test_judge_dst_fall_back_new_york(client, fake_http):
    fake_http(photon("New York", "photon_newyork"), sunrise("2026-10-31", "sunrise_ny_1031"))
    j = judge(client, area="New York", date="2026-10-31", start="23:00", episodes=[{"runtime": 60}] * 4).json()
    assert j["finish_at"] == "2026-11-01T02:00:00-05:00"       # 벽시계 계산이면 03:00 이 된다
    assert j["sunrise_at"] == "2026-11-01T06:26:24-05:00" and j["verdict"] == "SUCCESS"


def test_judge_warnings(client, fake_http):
    fake_http(*seoul_routes())
    assert "DAYTIME_START" in judge(client, start="12:00").json()["warnings"]
    excluded = judge(client, episodes=[{"runtime": 50}, {"runtime": None, "number": 2}]).json()
    assert excluded["warnings"] == ["EPISODES_EXCLUDED"] and excluded["excluded"][0]["number"] == 2


def test_judge_error_responses(client, fake_http):
    fake_http(*seoul_routes())
    r = judge(client, episodes=[])
    assert (r.status_code, r.json()["detail"]["code"]) == (400, "NO_EPISODES")
    r = judge(client, episodes=[{"runtime": None}])
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "NO_RUNTIME")
    assert judge(client, date="2026/11/20").status_code == 422        # 형식 검증
    assert judge(client, start="25:00").status_code == 422
    assert judge(client, area="").status_code == 422
    assert client.post("/api/raid/judge", json={"area": "Seoul"}).status_code == 422


def test_judge_sunrise_outage_hides_internals(client, fake_http):
    fake_http(photon("Seoul", "photon_seoul"), (lambda u, p: "sunrise" in u, {"_status": 500}))
    r = judge(client)
    assert r.status_code == 502
    assert r.json()["detail"] == {"code": "UPSTREAM", "message": "외부 정보를 가져오지 못했습니다."}


def test_weather_outage_does_not_affect_judge(client, fake_http):
    fake = fake_http(photon("Seoul", "photon_seoul"), sunrise("2026-11-20", "sunrise_seoul_1120"),
                     meteo({"_status": 599}))
    assert judge(client).status_code == 200
    assert not any("open-meteo" in url for url, _ in fake.calls)   # 판정은 날씨를 아예 호출하지 않는다
    assert client.get("/api/weather", params={"area": "Seoul", "date": "2026-11-21", "hour": 3}).status_code == 502
    assert any("open-meteo" in url for url, _ in fake.calls)       # 위 단언이 빈 검사가 아님을 보장


def test_weather_and_dawn_endpoints(client, fake_http):
    fake_http(*seoul_routes())
    w = client.get("/api/weather", params={"area": "Seoul", "date": "2026-11-21", "hour": 23}).json()
    assert (w["temperature_c"], w["cloud_cover_pct"], w["condition"]) == (-4.0, 0, "맑음")
    d = client.get("/api/dawn", params={"area": "Seoul", "date": "2026-11-20"}).json()   # start 기본값 12:00
    assert d["sunrise_at"] == "2026-11-21T07:17:38+09:00"
    assert client.get("/api/weather", params={"area": "Seoul", "date": "2026-11-21", "hour": 99}).status_code == 422


# ---- Intel ----

def test_intel_routes(client, fake_http):
    fake_http((lambda u, p: "search/shows" in u, RECORDED["tvmaze_search_stranger"]),
              tvmaze("/shows/2993", RECORDED["tvmaze_show_2993"]),
              tvmaze("/shows/2993/seasons", RECORDED["tvmaze_seasons_2993"]),
              tvmaze("/shows/2993/episodes", RECORDED["tvmaze_episodes_2993"]),
              tvmaze("/shows/1/episodes", {"_status": 404}), tvmaze("/shows/1", {"_status": 404}))
    assert client.get("/api/intel/shows", params={"q": "stranger things"}).json()["shows"][0]["title"] == "Stranger Things"
    assert len(client.get("/api/intel/shows/2993").json()["seasons"]) == 5
    eps = client.get("/api/intel/shows/2993/episodes", params={"season": 1}).json()["episodes"]
    assert sum(e["runtime"] for e in eps) == 405
    missing = client.get("/api/intel/shows/1")
    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "NO_RESULT")
    assert client.get("/api/intel/shows/2993/episodes").status_code == 422     # season 필수
    assert client.get("/api/intel/shows", params={"q": ""}).status_code == 422


# ---- Mission Log ----

def test_logs_are_grouped_by_session_and_deletable(client, fake_http):
    fake_http(*seoul_routes())
    a, b = new_session(client), new_session(client)
    ida, idb = a["X-Session-Id"], b["X-Session-Id"]
    assert client.post("/api/raid/judge", json=body(), headers=a).status_code == 200
    client.post("/api/raid/judge", json=body(), headers=b)
    client.get("/api/health", headers=b)

    listing = {s["session_id"]: s for s in client.get("/api/logs").json()}
    assert set(listing) == {ida, idb}
    detail = client.get(f"/api/logs/{ida}").json()["events"]
    assert [e["event"] for e in detail] == ["tool.call", "tool.result"]        # 다른 세션의 로그가 섞이지 않는다
    assert detail[0]["source"] == "get_dawn" and detail[0]["level"] == "INFO"
    assert detail[0]["id"] < detail[1]["id"] and detail[1]["duration_ms"] is not None
    assert detail[0]["request_id"] == detail[1]["request_id"] != "-"

    assert client.delete(f"/api/logs/{ida}").status_code == 204
    assert client.get(f"/api/logs/{ida}").status_code == 404
    assert client.delete(f"/api/logs/{ida}").status_code == 404
    assert client.get(f"/api/logs/{idb}").status_code == 200                    # 다른 세션은 그대로

def test_log_records_failures_with_level(client, fake_http):
    fake_http(photon("Seoul", "photon_seoul"), (lambda u, p: "sunrise" in u, {"_status": 500}))
    session = new_session(client)
    client.post("/api/raid/judge", json=body(), headers=session)
    events = client.get(f"/api/logs/{session['X-Session-Id']}").json()["events"]
    assert events[-1]["level"] == "WARN" and events[-1]["payload"]["code"] == "UPSTREAM"
    assert client.get("/api/logs").json()[0]["warnings"] == 1

def test_logs_cannot_be_modified(client, fake_http):
    fake_http(*seoul_routes())
    session = new_session(client)
    sid = session["X-Session-Id"]
    client.post("/api/raid/judge", json=body(), headers=session)
    for method in ("put", "patch", "post"):
        assert getattr(client, method)(f"/api/logs/{sid}", json={"x": 1}).status_code == 405
    assert client.get(f"/api/logs/{sid}").status_code == 200

def test_unowned_session_header_is_replaced_by_a_fresh_session(client, fake_http):
    fake_http(*seoul_routes())
    client.post("/api/raid/judge", json=body(), headers={"X-Session-Id": "forged-id!"})
    ids = [s["session_id"] for s in client.get("/api/logs").json()]
    assert len(ids) == 1 and ids[0] != "forged-id!" and ids[0].startswith("s-")   # 소유하지 않은 id 는 쓰지 않는다

def test_service_works_without_any_log_subscriber(client, fake_http):
    fake_http(*seoul_routes())
    bus._subscribers.clear()                      # 로깅 Agent 연결을 끊어도 (F3012)
    assert judge(client).status_code == 200       # 판정은 그대로 동작하고
    assert client.get("/api/logs").json() == []   # 기록만 쌓이지 않는다


# ---- LoggingAgent ----

def test_logging_agent_persists_and_has_no_update(tmp_path):
    path = tmp_path / "log.db"
    agent = LoggingAgent(path)
    agent.on_event({"session_id": "s1", "request_id": "r", "ts": "2026-11-20T00:00:00Z", "level": "ERROR",
                    "source": "x", "event": "e", "message": "한글 ✓", "duration_ms": 5, "payload": {"k": [1]}})
    reopened = LoggingAgent(path)
    assert reopened.sessions()[0]["errors"] == 1
    assert reopened.session("s1")[0]["message"] == "한글 ✓" and reopened.session("s1")[0]["payload"] == {"k": [1]}
    assert not any(hasattr(reopened, name) for name in ("update", "edit", "modify", "put"))
