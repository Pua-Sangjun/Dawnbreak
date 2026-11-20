from app import tools
from tests.conftest import RECORDED, meteo, photon, sunrise, tvmaze


def seoul(*extra):
    return (photon("Seoul", "photon_seoul"), sunrise("2026-11-20", "sunrise_seoul_1120"), *extra)


# ---- get_dawn (Sunrise-Sunset v2) ----

def test_dawn_picks_first_sunrise_after_start(fake_http):
    fake_http(*seoul())
    r = tools.get_dawn("Seoul", "2026-11-20", "23:00")["data"]
    assert r["tz"] == "Asia/Seoul"
    assert r["start_at"] == "2026-11-20T23:00:00+09:00"
    assert r["sunrise_at"] == "2026-11-21T07:17:38+09:00"        # 밤 11시 시작 → 다음 날 아침 일출
    assert r["day_sunrise_at"] == "2026-11-20T07:16:35+09:00"
    assert r["start_ambiguous"] is False


def test_dawn_after_midnight_start_uses_same_day_sunrise(fake_http):
    fake_http(*seoul())
    r = tools.get_dawn("Seoul", "2026-11-20", "03:00")["data"]
    assert r["sunrise_at"] == "2026-11-20T07:16:35+09:00"


def test_dawn_requests_two_days_and_uses_v2(fake_http):
    fake = fake_http(*seoul())
    tools.get_dawn("Seoul", "2026-11-20", "23:00")
    url, params = fake.calls[-1]
    assert url == "https://api.sunrise-sunset.org/v2"
    assert (params["date_start"], params["date_end"]) == ("2026-11-20", "2026-11-21")


def test_dawn_nonexistent_dst_time_is_rejected(fake_http):
    fake_http(photon("New York", "photon_newyork"), sunrise("2027-03-14", "sunrise_ny_2027_0314"))
    r = tools.get_dawn("New York", "2027-03-14", "02:30")           # 이 날 02:00 → 03:00 으로 건너뜀
    assert r["error"]["code"] == "BAD_ARGUMENT"


def test_dawn_ambiguous_dst_time_is_flagged(fake_http):
    fake_http(photon("New York", "photon_newyork"), sunrise("2026-11-01", "sunrise_ny_1101"))
    r = tools.get_dawn("New York", "2026-11-01", "01:30")["data"]   # 이 날 01:30 은 두 번 온다
    assert r["start_ambiguous"] is True
    assert r["start_at"] == "2026-11-01T01:30:00-04:00"             # 먼저 오는 쪽(EDT)
    assert r["sunrise_at"] == "2026-11-01T06:26:24-05:00"


def test_dawn_polar_night_has_no_sunrise(fake_http):
    fake_http(photon("Longyearbyen", "photon_svalbard"), sunrise("2026-12-21", "sunrise_svalbard_1221"))
    assert tools.get_dawn("Longyearbyen", "2026-12-21", "23:00")["error"]["code"] == "NO_SUNRISE"


def test_dawn_bad_arguments(fake_http):
    fake_http(*seoul())
    assert tools.get_dawn("Seoul", "2026/11/20", "23:00")["error"]["code"] == "BAD_ARGUMENT"
    assert tools.get_dawn("Seoul", "2026-11-20", "25:99")["error"]["code"] == "BAD_ARGUMENT"
    assert tools.get_dawn("Seoul", "2026-11-20", "")["error"]["code"] == "BAD_ARGUMENT"
    assert tools.get_dawn("  ", "2026-11-20", "23:00")["error"]["code"] == "BAD_ARGUMENT"


def test_dawn_upstream_failures(fake_http):
    for status in (400, 429, 500, 598, 599):
        fake_http(photon("Seoul", "photon_seoul"), (lambda u, p: u == tools.SUNRISE, {"_status": status}))
        assert tools.get_dawn("Seoul", "2026-11-20", "23:00")["error"]["code"] == "UPSTREAM", status


def test_dawn_malformed_responses(fake_http):
    cases = [{"tzid": "Asia/Seoul"}, {"days": []}, {"tzid": "Not/AZone", "days": [{"sunrise": "2026-11-21T07:00:00+09:00"}]},
             {"tzid": "Asia/Seoul", "days": ["x", 3]}]
    for payload in cases:
        fake_http(photon("Seoul", "photon_seoul"), (lambda u, p: u == tools.SUNRISE, payload))
        assert tools.get_dawn("Seoul", "2026-11-20", "23:00")["ok"] is False, payload


def feature(name, kind, lon, lat, country="United States"):
    return {"geometry": {"coordinates": [lon, lat]}, "properties": {"name": name, "type": kind, "country": country}}


def test_geocode_prefers_city_over_same_named_state(fake_http):
    fake_http(photon("New York", "photon_newyork"))        # 실제 응답: 도시 + 주(120km 떨어짐)
    r = tools.geocode("New York")["data"]
    assert (round(r["lat"], 2), round(r["lon"], 2)) == (40.71, -74.01)


def test_geocode_still_rejects_same_named_cities_far_apart(fake_http):
    # 합성 데이터: 서로 멀리 있는 같은 이름의 도시 둘
    two = {"features": [feature("Springfield", "city", -89.65, 39.80), feature("Springfield", "city", -72.59, 42.10)]}
    fake_http((lambda u, p: u == tools.PHOTON, two))
    assert tools.geocode("Springfield")["error"]["code"] == "AMBIGUOUS"


def test_dawn_unknown_place(fake_http):
    fake_http((lambda u, p: u == tools.PHOTON, {"features": []}))
    assert tools.get_dawn("Atlantis", "2026-11-20", "23:00")["error"]["code"] == "NO_RESULT"


# ---- get_night_weather (Open-Meteo) ----

def test_weather_fields(fake_http):
    fake_http(photon("Seoul", "photon_seoul"), meteo(RECORDED["meteo_seoul_1121"]))
    r = tools.get_night_weather("Seoul", "2026-11-21", 23)["data"]
    assert (r["temperature_c"], r["precipitation_mm"], r["cloud_cover_pct"], r["precip_probability"]) == (-4.0, 0.0, 0, 0)
    assert r["condition"] == "맑음" and r["timezone"] == "Asia/Seoul"


def test_weather_failures_are_isolated_codes(fake_http):
    place = photon("Seoul", "photon_seoul")
    fake_http(place, meteo({"_status": 400}))
    assert tools.get_night_weather("Seoul", "2027-06-01", 3)["error"]["code"] == "NO_RESULT"   # 예보 범위 밖
    fake_http(place, meteo({"_status": 599}))
    assert tools.get_night_weather("Seoul", "2026-11-21", 3)["error"]["code"] == "UPSTREAM"
    fake_http(place, meteo(RECORDED["meteo_seoul_1121"]))
    assert tools.get_night_weather("Seoul", "2026-11-22", 3)["error"]["code"] == "NO_RESULT"    # 그 날짜 값 없음
    assert tools.get_night_weather("Seoul", "2026-11-21", 24)["error"]["code"] == "BAD_ARGUMENT"
    assert tools.get_night_weather("Seoul", "2026-11-21", "x")["error"]["code"] == "BAD_ARGUMENT"


def test_weather_missing_values_stay_none(fake_http):
    sparse = {"timezone": "Asia/Seoul", "hourly": {"time": ["2026-11-21T03:00"], "temperature_2m": [1.5]}}
    fake_http(photon("Seoul", "photon_seoul"), meteo(sparse))
    r = tools.get_night_weather("Seoul", "2026-11-21", 3)["data"]
    assert r["temperature_c"] == 1.5
    assert r["cloud_cover_pct"] is None and r["condition"] is None   # 없는 값을 지어내지 않는다


def test_weather_label_table():
    assert [tools._weather_label(c) for c in (0, 1, 3, 45, 61, 73, 95)] == \
        ["맑음", "구름 조금", "흐림", "안개", "비", "눈", "뇌우"]
    assert tools._weather_label(None) is None


# ---- TVMaze ----

def test_show_search_returns_display_fields(fake_http):
    fake_http((lambda u, p: u == f"{tools.TVMAZE}/search/shows" and p.get("q") == "stranger things",
               RECORDED["tvmaze_search_stranger"]))
    r = tools.search_candidates(query="stranger things")["data"]
    first = r["shows"][0]
    assert first["title"] == "Stranger Things" and first["show_id"] == 2993
    assert first["average_runtime"] == 65 and "premiered" in first


def test_show_search_no_result_and_failure(fake_http):
    fake_http((lambda u, p: "search/shows" in u, []))
    assert tools.search_candidates(query="zzzz")["error"]["code"] == "NO_RESULT"
    fake_http((lambda u, p: "search/shows" in u, {"_status": 429}))
    assert tools.search_candidates(query="x")["error"]["code"] == "UPSTREAM"


def test_show_details_with_seasons(fake_http):
    fake_http(tvmaze("/shows/2993", RECORDED["tvmaze_show_2993"]),
              tvmaze("/shows/2993/seasons", RECORDED["tvmaze_seasons_2993"]))
    r = tools.get_show_details(2993)["data"]
    assert r["title"] == "Stranger Things" and r["average_runtime"] == 65
    assert [s["season"] for s in r["seasons"]] == [1, 2, 3, 4, 5]
    assert r["seasons"][0]["episode_count"] == 8


def test_show_details_errors(fake_http):
    fake_http(tvmaze("/shows/999", {"_status": 404}))
    assert tools.get_show_details(999)["error"]["code"] == "NO_RESULT"
    fake_http(tvmaze("/shows/2993", RECORDED["tvmaze_show_2993"]), tvmaze("/shows/2993/seasons", {"_status": 500}))
    assert tools.get_show_details(2993)["error"]["code"] == "UPSTREAM"
    assert tools.get_show_details("abc")["error"]["code"] == "BAD_ARGUMENT"


def episodes_route(payload=None):
    return tvmaze("/shows/2993/episodes", payload if payload is not None else RECORDED["tvmaze_episodes_2993"])


def test_season_episodes_have_runtimes(fake_http):
    fake_http(tvmaze("/shows/2993", RECORDED["tvmaze_show_2993"]), episodes_route())
    r = tools.get_show_runtime(2993, 1)["data"]
    assert [e["runtime"] for e in r["episodes"]] == [49, 56, 52, 51, 53, 47, 42, 55]
    assert r["scope"] == "season"
    one = tools.get_show_runtime(2993, 1, 3)["data"]
    assert one["scope"] == "episode" and one["episodes"][0]["runtime"] == 52


def test_runtime_missing_is_not_invented(fake_http):
    # 합성 데이터: 일부/전부 runtime 이 null 인 경우 (녹화한 응답에는 이런 회차가 없었다)
    partial = [{"name": "A", "season": 1, "number": 1, "runtime": None}, {"name": "B", "season": 1, "number": 2, "runtime": 40}]
    fake_http(tvmaze("/shows/2993", RECORDED["tvmaze_show_2993"]), episodes_route(partial))
    r = tools.get_show_runtime(2993, 1)["data"]
    assert [e["runtime"] for e in r["episodes"]] == [None, 40]
    fake_http(tvmaze("/shows/2993", RECORDED["tvmaze_show_2993"]), episodes_route(partial[:1]))
    assert tools.get_show_runtime(2993, 1)["error"]["code"] == "NO_RUNTIME"


def test_runtime_bad_season_and_arguments(fake_http):
    fake_http(tvmaze("/shows/2993", RECORDED["tvmaze_show_2993"]), episodes_route())
    assert tools.get_show_runtime(2993, 99)["error"]["code"] == "NO_RESULT"
    assert tools.get_show_runtime("x", 1)["error"]["code"] == "BAD_ARGUMENT"
    assert tools.get_show_runtime(2993, 1, "z")["error"]["code"] == "BAD_ARGUMENT"


# ---- run_tool ----

def test_run_tool_emits_events_and_never_raises(fake_http, events):
    fake_http()
    assert tools.run_tool("nope")["error"]["code"] == "NOT_FOUND"
    assert tools.run_tool("get_show_details", wrong_arg=1)["error"]["code"] == "UPSTREAM"   # TypeError 도 밖으로 안 나간다
    names = [e["event"] for e in events]
    assert names == ["tool.call", "tool.error", "tool.result"]
    assert events[-1]["level"] == "WARN" and events[-1]["duration_ms"] is not None
    assert events[1]["level"] == "ERROR" and events[1]["message"] == "TypeError"


# ---- 다음 일출 선택 규칙: 시작 이후 '첫' 일출 ----

def test_dawn_rule_start_just_before_or_after_the_sunrise_minute(fake_http):
    fake_http(*seoul())                                  # 11/20 일출 07:16:35, 11/21 일출 07:17:38
    before = tools.get_dawn("Seoul", "2026-11-20", "07:16")["data"]
    after = tools.get_dawn("Seoul", "2026-11-20", "07:17")["data"]
    assert before["sunrise_at"] == "2026-11-20T07:16:35+09:00"     # 일출 35초 전 시작 → 그날 일출
    assert after["sunrise_at"] == "2026-11-21T07:17:38+09:00"      # 일출 25초 후 시작 → 다음 날 일출


# ---- 좌표 재사용 · 도시 후보 · 지금 이후 첫 일출 ----

def test_locate_validates_coordinates():
    assert tools._locate("x", 91, 0)["error"]["code"] == "BAD_ARGUMENT"
    assert tools._locate("x", "a", 0)["error"]["code"] == "BAD_ARGUMENT"
    assert tools._locate("x", 10, 20)["data"]["resolved_name"] == "x"


def test_search_places_lists_candidates_cities_first(fake_http):
    fake_http(photon("New York", "photon_newyork"))
    r = tools.search_places("New York")["data"]
    assert [p["kind"] for p in r["places"][:2]] == ["city", "state"]
    assert tools.search_places("  ")["error"]["code"] == "BAD_ARGUMENT"


def test_search_places_skips_malformed_features(fake_http):
    bad = {"features": [{"properties": {}, "geometry": {"coordinates": [1, 2]}}, {"properties": {"name": "X"}, "geometry": {}},
                        feature("Good", "city", 10, 20)]}
    fake_http((lambda u, p: u == tools.PHOTON, bad))
    assert [p["name"] for p in tools.search_places("g")["data"]["places"]] == ["Good"]


def window_route(payload):
    return (lambda u, p: u == tools.SUNRISE), payload


def test_next_sunrise_picks_first_one_after_now(fake_http):
    from datetime import datetime, timezone
    fake = fake_http(window_route(RECORDED["sunrise_seoul_1119_1121"]))
    evening = tools.get_next_sunrise(37.5667, 126.9783, now=datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc))["data"]  # 19:00 KST
    assert evening["sunrise_at"] == "2026-11-21T07:17:38+09:00" and evening["tz"] == "Asia/Seoul"
    assert evening["now"] == "2026-11-20T19:00:00+09:00"
    pre_dawn = tools.get_next_sunrise(37.5667, 126.9783, now=datetime(2026, 11, 19, 20, 0, tzinfo=timezone.utc))["data"]  # 05:00 KST
    assert pre_dawn["sunrise_at"] == "2026-11-20T07:16:35+09:00"
    url, params = fake.calls[0]
    assert (params["date_start"], params["date_end"]) == ("2026-11-19", "2026-11-21")     # UTC 날짜 앞뒤 하루


def test_next_sunrise_errors(fake_http):
    from datetime import datetime, timezone
    fake_http(window_route(RECORDED["sunrise_svalbard_1221"]))
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    assert tools.get_next_sunrise(78.2, 15.6, now=now)["error"]["code"] == "NO_SUNRISE"
    assert tools.get_next_sunrise(78.2, 15.6, now=datetime(2026, 12, 21))["error"]["code"] == "BAD_ARGUMENT"
    assert tools.get_next_sunrise(200, 0)["error"]["code"] == "BAD_ARGUMENT"
    fake_http(window_route({"_status": 500}))
    assert tools.get_next_sunrise(1, 1, now=now)["error"]["code"] == "UPSTREAM"


# ---- search_candidates 날짜 모드 (F3002): 기준 날짜 기본값과 '요청한 기준 vs 실제 조회한 기준' ----

EPISODE = {"id": 1, "name": "Pilot", "season": 1, "number": 1, "show": {"id": 77, "name": "Night Show"}}
SCHEDULE = lambda predicate, payload: (lambda u, p: u == f"{tools.TVMAZE}/schedule" and predicate(p), payload)


def test_candidates_without_a_date_use_today_as_the_default(fake_http, monkeypatch):
    monkeypatch.setenv("DAWNBREAK_TODAY", "2026-11-20")
    http = fake_http(SCHEDULE(lambda p: True, [EPISODE]))
    data = tools.search_candidates()["data"]
    assert http.calls[0][1] == {"country": "US", "date": "2026-11-20"}                         # 정의한 기본값(오늘)이 적용된다
    assert (data["mode"], data["requested_date"], data["actual_date"], data["estimated"]) == ("schedule", "2026-11-20", "2026-11-20", False)
    assert data["shows"][0]["title"] == "Night Show"


def test_unavailable_requested_date_is_reported_as_estimated_with_the_actual_date(fake_http, monkeypatch):
    """미래 날짜처럼 편성이 비어 있으면 오늘 편성으로 대신 조회하고, 그 사실(estimated, 실제 날짜)을 응답에 밝힌다."""
    monkeypatch.setenv("DAWNBREAK_TODAY", "2026-11-20")
    fake_http(SCHEDULE(lambda p: p["date"] == "2027-01-01", []), SCHEDULE(lambda p: p["date"] == "2026-11-20", [EPISODE]))
    data = tools.search_candidates(date="2027-01-01")["data"]
    assert (data["requested_date"], data["actual_date"], data["estimated"]) == ("2027-01-01", "2026-11-20", True)


def test_empty_schedule_for_today_is_no_result_and_bad_date_is_rejected(fake_http, monkeypatch):
    monkeypatch.setenv("DAWNBREAK_TODAY", "2026-11-20")
    fake_http(SCHEDULE(lambda p: True, []))
    assert tools.search_candidates(date="2026-11-20")["error"]["code"] == "NO_RESULT"
    assert tools.search_candidates(date="내일")["error"]["code"] == "BAD_ARGUMENT"
    fake_http(SCHEDULE(lambda p: True, {"_status": 500}))
    assert tools.search_candidates(date="2026-11-20")["error"]["code"] == "UPSTREAM"
