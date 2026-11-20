import requests

from app import http_client
from app.http_client import LiveHttp


class FakeResponse:
    def __init__(self, status=200, payload=None, bad_json=False):
        self.status_code, self._payload, self._bad = status, payload, bad_json

    def json(self):
        if self._bad:
            raise ValueError("not json")
        return self._payload


def patch_get(monkeypatch, *outcomes):
    calls = []
    queue = list(outcomes)

    def fake_get(url, **kwargs):
        calls.append(url)
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(http_client.requests, "get", fake_get)
    return calls


URL = "https://api.tvmaze.com/shows/1"


def test_success_is_cached_and_logged_once(monkeypatch, events):
    calls = patch_get(monkeypatch, FakeResponse(200, {"id": 1}))
    client = LiveHttp()
    assert client.get_json(URL) == {"id": 1}
    assert client.get_json(URL) == {"id": 1}          # 두 번째는 캐시
    assert len(calls) == 1
    assert [e["event"] for e in events] == ["api.request"]
    e = events[0]
    assert (e["source"], e["level"], e["payload"]["status"]) == ("tvmaze", "INFO", 200)
    assert e["payload"]["endpoint"] == "api.tvmaze.com/shows/1" and e["duration_ms"] >= 0


def test_query_values_are_not_logged(monkeypatch, events):
    patch_get(monkeypatch, FakeResponse(200, {}))
    LiveHttp().get_json("https://api.sunrise-sunset.org/v2", {"lat": 37.5, "lng": 126.9})
    assert "37.5" not in str(events[0]) and "126.9" not in str(events[0])


def test_failures_map_to_status_codes_and_are_not_cached(monkeypatch, events):
    outcomes = [requests.Timeout(), requests.ConnectionError(), FakeResponse(404), FakeResponse(429),
                FakeResponse(500), FakeResponse(200, bad_json=True)]
    patch_get(monkeypatch, *outcomes)
    client = LiveHttp()
    got = [client.get_json(URL) for _ in outcomes]
    assert got == [{"_status": s} for s in (598, 599, 404, 429, 500, 599)]
    assert [e["level"] for e in events] == ["ERROR", "ERROR", "WARN", "WARN", "ERROR", "ERROR"]
    assert client._cache == {}


def test_slow_response_is_a_warning(monkeypatch, events):
    patch_get(monkeypatch, FakeResponse(200, {}))
    monkeypatch.setattr(http_client.time, "perf_counter", iter([0.0, 3.5]).__next__)
    LiveHttp().get_json(URL)
    assert events[0]["level"] == "WARN" and events[0]["duration_ms"] == 3500


def test_cache_expires(monkeypatch):
    calls = patch_get(monkeypatch, FakeResponse(200, {"n": 1}), FakeResponse(200, {"n": 2}))
    expired = http_client.CACHE_TTL_SEC + 1
    clock = iter([0.0, 0.0, expired, expired])   # 저장, 조회(유효), 조회(만료), 다시 저장
    monkeypatch.setattr(http_client.time, "monotonic", lambda: next(clock))
    client = LiveHttp()
    assert client.get_json(URL) == {"n": 1}
    assert client.get_json(URL) == {"n": 1}
    assert client.get_json(URL) == {"n": 2} and len(calls) == 2


def test_subscriber_failure_does_not_break_requests(monkeypatch):
    from app.events import bus
    patch_get(monkeypatch, FakeResponse(200, {"ok": 1}))
    bus._subscribers.clear()
    bus.subscribe(lambda m: 1 / 0)
    try:
        assert LiveHttp().get_json(URL) == {"ok": 1}
    finally:
        bus._subscribers.clear()
