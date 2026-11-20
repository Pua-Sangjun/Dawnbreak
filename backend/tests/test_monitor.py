from datetime import datetime, timedelta, timezone

import pytest

from app.monitor import MIN_SAMPLES, classify, percentile95, summarize

NOW = datetime(2026, 11, 20, 12, 30, tzinfo=timezone.utc)
SOURCES = ["tvmaze", "photon"]


def row(minutes_ago, source="tvmaze", status=200, ms=100, message=None):
    ts = (NOW - timedelta(minutes=minutes_ago)).isoformat(timespec="milliseconds")
    return {"ts": ts, "source": source, "status": status, "duration_ms": ms, "message": message or f"GET /x -> {status}"}


def tool(request_id, event="tool.call", name="get_dawn", **payload):
    return {"request_id": request_id, "ts": NOW.isoformat(), "tool": name, "event": event, "payload": payload}


def run(rows, tools=(), **kw):
    return summarize(rows, list(tools), now=NOW, hours=kw.pop("hours", 24), sources=kw.pop("sources", SOURCES), **kw)


def api(summary, source="tvmaze"):
    return next(a for a in summary["apis"] if a["source"] == source)


# ---- 분류 · 백분위 ----

@pytest.mark.parametrize("status,expected", [(200, "ok"), (204, "ok"), (301, "ok"), (400, "client_error"), (404, "client_error"),
                                             (429, "unavailable"), (500, "unavailable"), (503, "unavailable"),
                                             (598, "unavailable"), (599, "unavailable"), (None, "unavailable")])
def test_status_classification(status, expected):
    assert classify(status) == expected


def test_p95_is_nearest_rank():
    assert percentile95([]) is None
    assert percentile95([7]) == 7
    assert percentile95(list(range(1, 21))) == 19            # 20개 → 19번째 (ceil(0.95*20)=19)
    assert percentile95(list(range(1, 11))) == 10            # 10개 → ceil(9.5)=10번째
    assert percentile95([5, 1, 3]) == 5                      # 정렬하지 않은 입력도 같다


# ---- 데이터 부족: 상태를 단정하지 않는다 ----

def test_no_data_is_reported_as_insufficient_not_healthy():
    s = run([])
    assert [a["state"] for a in s["apis"]] == ["insufficient", "insufficient"] and s["overall"] == "insufficient"
    a = api(s)
    assert (a["requests"], a["success_rate"], a["failure_rate"], a["avg_ms"], a["p95_ms"], a["last_success_at"]) == (0, None, None, None, None, None)


def test_below_the_minimum_sample_size_no_verdict_is_made():
    rows = [row(i, status=500) for i in range(MIN_SAMPLES - 1)]       # 4건 전부 실패여도 단정하지 않는다
    a = api(run(rows))
    assert a["state"] == "insufficient" and a["requests"] == 4 and a["failures"] == 4 and a["p95_ms"] is None
    assert "표본 4건" in a["reasons"][0]
    assert run(rows)["anomalies"] == []                               # 이상 징후도 만들지 않는다


def test_exactly_the_minimum_sample_size_is_evaluated():
    a = api(run([row(i) for i in range(MIN_SAMPLES)]))
    assert a["state"] == "healthy" and a["p95_ms"] == 100


# ---- 상태 판정 ----

def test_healthy_and_rates():
    rows = [row(i, ms=100 + i) for i in range(9)] + [row(20, status=404)]       # 404 는 요청 문제(실패이지만 API 장애는 아님)
    s = run(rows)
    a = api(s)
    assert a["state"] == "healthy" and a["unavailable"] == 0
    assert (a["requests"], a["success"], a["failures"]) == (10, 9, 1)
    assert (a["success_rate"], a["failure_rate"]) == (0.9, 0.1)
    assert a["status_codes"] == {"200": 9, "404": 1}
    assert s["overall"] == "ok"


def test_unavailable_rate_makes_it_degraded_then_down():
    ten = [row(i) for i in range(9)]
    assert api(run(ten + [row(30, status=429)]))["state"] == "degraded"        # 10% → 불안정 (429 는 사용 불가로 센다)
    assert api(run([row(i) for i in range(5)] + [row(10 + i, status=500) for i in range(5)]))["state"] == "down"   # 50% → 중단


def test_three_consecutive_failures_mean_down_even_with_a_good_history():
    rows = [row(100 + i) for i in range(30)] + [row(3, status=503), row(2, status=599), row(1, status=598)]
    s = run(rows)
    assert api(s)["state"] == "down" and "연속" in api(s)["reasons"][0]
    rules = {x["rule"] for x in s["anomalies"]}
    assert "repeated_failures" in rules and s["overall"] == "critical"


def test_slow_p95_makes_it_degraded():
    rows = [row(i, ms=100) for i in range(18)] + [row(40, ms=5000), row(41, ms=6000)]      # p95 = 19번째 = 5000
    a = api(run(rows))
    assert a["state"] == "degraded" and a["p95_ms"] == 5000 and "p95" in a["reasons"][0]


def test_averages_and_last_seen_times_come_from_the_data():
    rows = [row(50, ms=100), row(40, ms=200), row(30, status=500, ms=300), row(20, ms=400), row(10, ms=500)]
    a = api(run(rows))
    assert a["avg_ms"] == 300
    assert a["last_success_at"] == row(10)["ts"] and a["last_failure_at"] == row(30)["ts"]
    assert api(run([row(i) for i in range(6)]))["last_failure_at"] is None


def test_each_api_is_judged_separately():
    rows = [row(i, "tvmaze") for i in range(6)] + [row(i, "photon", status=500) for i in range(6)]
    s = run(rows)
    assert (api(s, "tvmaze")["state"], api(s, "photon")["state"]) == ("healthy", "down")
    assert s["overall"] == "critical"


def test_unknown_sources_seen_in_the_data_are_included():
    s = run([row(1, "kakao")], sources=["tvmaze"])
    assert {a["source"] for a in s["apis"]} == {"tvmaze", "kakao"}


# ---- 시간대별 추이 ----

def test_hourly_buckets_cover_the_window_and_count_failures():
    rows = [row(5), row(10, status=500), row(70), row(130), row(60 * 5, status=404)]
    s = run(rows, hours=3)
    assert len(s["hourly"]) == 3
    assert [h["hour_start"][11:13] for h in s["hourly"]] == ["10", "11", "12"]                    # 12:30 기준 10·11·12시
    assert [(h["requests"], h["failures"]) for h in s["hourly"]] == [(1, 0), (1, 0), (2, 1)]
    assert sum(h["requests"] for h in s["hourly"]) == s["totals"]["requests"] == 4                # 5시간 전 행은 창 밖


def test_hour_boundary_belongs_to_the_new_hour():
    at_noon = {"ts": datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc).isoformat(timespec="milliseconds"),
               "source": "tvmaze", "status": 200, "duration_ms": 1, "message": "m"}
    before = {**at_noon, "ts": datetime(2026, 11, 20, 11, 59, 59, 999000, tzinfo=timezone.utc).isoformat(timespec="milliseconds")}
    s = run([at_noon, before], hours=2)
    assert [h["requests"] for h in s["hourly"]] == [1, 1]
    assert [x["requests"] for x in api(s)["series"]] == [1, 1]


def test_rows_before_the_window_are_ignored():
    old = row(60 * 24 * 3)
    assert run([old], hours=24)["totals"]["requests"] == 0
    assert run([old], hours=168)["totals"]["requests"] == 1


# ---- 최근 오류 ----

def test_recent_errors_are_newest_first_and_limited():
    rows = [row(i, status=500 if i % 2 else 404) for i in range(1, 30)] + [row(0)]
    errors = run(rows)["recent_errors"]
    assert len(errors) == 10 and errors[0]["ts"] == row(1)["ts"]
    assert {e["category"] for e in errors} == {"unavailable", "client_error"}
    assert all(e["status"] != 200 for e in errors)


# ---- 이상 징후 ----

def test_slow_response_and_failure_spike_are_reported_with_evidence():
    rows = [row(i, ms=4000) for i in range(8)] + [row(20, status=500, ms=4000), row(21, status=500, ms=4000)]
    rules = {x["rule"]: x for x in run(rows)["anomalies"]}
    assert rules["slow_response"]["evidence"] == {"p95_ms": 4000, "threshold_ms": 3000, "samples": 10}
    assert rules["failure_spike"]["severity"] == "warn" and rules["failure_spike"]["evidence"]["unavailable"] == 2


def test_repeated_identical_tool_calls_are_flagged_only_within_one_request():
    same = {"args": {"area": "Seoul", "date": "2026-11-20", "start": "23:00"}}
    within_one_request = [tool("req-1", **same) for _ in range(3)]
    flagged = [x for x in run([], within_one_request)["anomalies"] if x["rule"] == "repeated_tool_call"]
    assert len(flagged) == 1 and flagged[0]["evidence"] == {"tool": "get_dawn", "count": 3, "request_id": "req-1"}

    across_requests = [tool(f"req-{i}", **same) for i in range(10)]      # 판정 API 는 요청마다 같은 입력으로 부른다 — 정상
    assert not [x for x in run([], across_requests)["anomalies"] if x["rule"] == "repeated_tool_call"]
    different_inputs = [tool("req-1", args={"n": i}) for i in range(5)]
    assert not run([], different_inputs)["anomalies"]
    assert not run([], [tool("-", **same) for _ in range(5)])["anomalies"]         # 요청 id 가 없으면 묶지 않는다


def test_missing_runtime_is_an_info_level_anomaly():
    results = [tool(f"r{i}", event="tool.result", name="get_show_runtime", ok=False, code="NO_RUNTIME") for i in range(3)]
    found = [x for x in run([], results)["anomalies"] if x["rule"] == "missing_runtime"]
    assert len(found) == 1 and found[0]["severity"] == "info" and found[0]["evidence"] == {"count": 3}
    assert not [x for x in run([], results[:2])["anomalies"]]


# ---- F3020: 근거가 없으면 '이상 없음'이 아니라 '판정 불가' ----

def test_rules_that_need_agent_events_are_not_evaluable_instead_of_ok():
    s = run([row(i) for i in range(10)])
    rules = {x["rule"]: x for x in s["not_evaluable"]}
    assert set(rules) == {"excessive_replanning", "unplanned_tool_call"}
    assert all("판정할 수 없습니다" in x["reason"] for x in rules.values())
    assert s["diagnosis"]["available"] is False and "LLM" in s["diagnosis"]["reason"]
    assert "excessive_replanning" not in {x["rule"] for x in s["anomalies"]}


def test_definitions_state_what_is_measured():
    d = run([])["definitions"]
    assert "캐시" in d["measured_from"] and d["min_samples"] == MIN_SAMPLES and d["thresholds"]["slow_p95_ms"] == 3000
    assert run([], retention={"max_events": 5})["retention"] == {"max_events": 5}


# ---- API ----

def publish(client, source, status, ms, minutes_ago=0):
    ts = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat(timespec="milliseconds")
    client.app.state.logging_agent.on_event({"session_id": "s-x", "owner_id": None, "request_id": "r", "ts": ts, "level": "INFO",
                                             "source": source, "event": "api.request", "message": f"GET /p -> {status}",
                                             "duration_ms": ms, "payload": {"status": status}})


def test_monitor_endpoint_aggregates_stored_events(client):
    for i in range(6):
        publish(client, "tvmaze", 200, 100 + i)
    publish(client, "tvmaze", 500, 900)
    s = client.get("/api/monitor/summary").json()
    a = api(s)
    assert (a["requests"], a["success"], a["failures"]) == (7, 6, 1)
    assert a["state"] == "degraded" and a["status_codes"] == {"200": 6, "500": 1}       # 7건 중 1건(14%)이 사용 불가
    assert api(s, "photon")["state"] == "insufficient"                                  # 호출 기록이 없는 API 도 목록에 나온다
    assert s["window"]["hours"] == 24 and len(s["hourly"]) == 24 and s["retention"]["events"] == 7
    assert s["retention"]["max_age_days"] == 30 and s["retention"]["max_events"] == 50_000


def test_monitor_endpoint_never_returns_session_identifiers(client):
    publish(client, "tvmaze", 500, 50)
    text = client.get("/api/monitor/summary").text
    assert "s-x" not in text and "session_id" not in text


def test_monitor_window_is_validated(client):
    assert client.get("/api/monitor/summary", params={"hours": 0}).status_code == 422
    assert client.get("/api/monitor/summary", params={"hours": 169}).status_code == 422
    assert len(client.get("/api/monitor/summary", params={"hours": 168}).json()["hourly"]) == 168
    assert len(client.get("/api/monitor/summary", params={"hours": 1}).json()["hourly"]) == 1
