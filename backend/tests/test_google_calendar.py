"""F3023 Google Calendar 구현체: 실제 Google 에 접속하지 않고(가짜 HTTP) 같은 CalendarProvider 계약을 지키는지 확인한다.
실제 Google 에 대한 확인은 scripts/google_connect.py --smoke 로 따로 했다 (docs/SUBMISSION_AUDIT.md)."""

import json
from urllib.parse import parse_qs, urlparse

import pytest

from app import tools
from app.calendar_store import LocalCalendar
from app.google_calendar import API, TOKEN_URL, GoogleCalendar, NotAuthorized, calendar_from_env, event_id
from app.raid_store import RaidStore
from tests.test_calendar import saved_raid


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body if body is not None else {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")


class FakeHttp:
    """Google 대역: 토큰 엔드포인트와 events API 를 흉내 낸다. 호출 기록을 남긴다."""

    def __init__(self):
        self.calls, self.events, self.token_status, self.items = [], {}, 200, []

    def post(self, url, data=None, timeout=None):
        self.calls.append(("POST", url, dict(data or {})))
        if self.token_status != 200:
            return Resp(self.token_status, {"error": "invalid_grant", "error_description": "secret detail"})
        if data["grant_type"] == "authorization_code":
            return Resp(200, {"access_token": "AT1", "refresh_token": "RT1", "expires_in": 3600})
        return Resp(200, {"access_token": "AT2", "expires_in": 3600})

    def request(self, method, url, headers=None, timeout=None, params=None, json=None):
        self.calls.append((method, url, {"auth": headers["Authorization"], "params": params, "json": json}))
        if method == "GET" and url == API:
            return Resp(200, {"items": self.items})
        eid = url.rsplit("/", 1)[-1]
        if method == "POST":
            if json["id"] in self.events:
                return Resp(409)
            self.events[json["id"]] = {**json, "status": "confirmed"}
            return Resp(200, {"id": json["id"]})
        if method == "GET":
            return Resp(200, self.events[eid])
        if method == "PUT":
            self.events[eid] = {**json, "status": "confirmed"}
            return Resp(200)
        raise AssertionError(method)


@pytest.fixture
def google(tmp_path):
    http = FakeHttp()
    t = [1000.0]
    cal = GoogleCalendar("cid", "csecret", "http://localhost:8000/cb", str(tmp_path / "g.db"), http=http, now=lambda: t[0])
    cal.exchange_code("code123")
    return cal, http, t


def test_authorize_url_asks_for_offline_event_scope_and_state():
    cal = GoogleCalendar("cid", "csecret", "http://localhost:8000/cb", ":memory:", http=FakeHttp())
    q = parse_qs(urlparse(cal.authorize_url("st8")).query)
    assert q["client_id"] == ["cid"] and q["state"] == ["st8"] and q["access_type"] == ["offline"] and q["response_type"] == ["code"]
    assert q["scope"] == ["https://www.googleapis.com/auth/calendar.events"] and "client_secret" not in q  # 비밀은 URL 에 없다


def test_not_connected_is_a_failure_not_an_empty_calendar(tmp_path):
    cal = GoogleCalendar("cid", "csecret", "http://x/cb", str(tmp_path / "g.db"), http=FakeHttp())
    store = RaidStore(str(tmp_path / "g.db"))
    tools.set_calendar(cal, store)
    assert not cal.is_authorized()
    assert tools.run_tool("get_free_busy", date="2026-11-20", tz="Asia/Seoul")["error"]["code"] == "UPSTREAM"
    assert tools.run_tool("create_calendar_event", raid_id=saved_raid(store)["id"])["error"]["code"] == "UPSTREAM"


def test_exchange_code_stores_tokens_and_marks_authorized(google):
    cal, http, _ = google
    assert cal.is_authorized()
    assert http.calls[0][2]["grant_type"] == "authorization_code" and http.calls[0][2]["code"] == "code123"


def test_access_token_is_reused_until_near_expiry_then_refreshed(google):
    cal, http, t = google
    cal.busy("2026-11-20", "Asia/Seoul")
    cal.busy("2026-11-20", "Asia/Seoul")
    assert [c[2]["auth"] for c in http.calls if c[0] == "GET"] == ["Bearer AT1", "Bearer AT1"]    # 만료 전에는 다시 받지 않는다
    t[0] += 3600
    cal.busy("2026-11-20", "Asia/Seoul")
    assert [c for c in http.calls if c[0] == "POST"][-1][2]["grant_type"] == "refresh_token"
    assert [c[2]["auth"] for c in http.calls if c[0] == "GET"][-1] == "Bearer AT2"


def test_revoked_token_becomes_a_failure_without_leaking_details(google, tmp_path):
    cal, http, t = google
    http.token_status, t[0] = 400, t[0] + 4000
    store = RaidStore(str(tmp_path / "g.db"))
    tools.set_calendar(cal, store)
    res = tools.run_tool("get_free_busy", date="2026-11-20", tz="Asia/Seoul")
    assert res["error"]["code"] == "UPSTREAM" and "secret detail" not in json.dumps(res) and "invalid_grant" not in json.dumps(res)
    with pytest.raises(NotAuthorized):
        cal.busy("2026-11-20", "Asia/Seoul")


def test_busy_asks_for_the_local_calendar_day_and_returns_the_provider_shape(google):
    cal, http, _ = google
    http.items = [
        {"summary": "회의", "start": {"dateTime": "2026-11-20T14:00:00Z"}, "end": {"dateTime": "2026-11-20T15:00:00Z"}},
        {"start": {"dateTime": "2026-11-20T22:00:00+09:00"}, "end": {"dateTime": "2026-11-20T23:00:00+09:00"}},
        {"summary": "취소됨", "status": "cancelled", "start": {"dateTime": "2026-11-20T01:00:00Z"}, "end": {"dateTime": "2026-11-20T02:00:00Z"}},
        {"summary": "한가함", "transparency": "transparent", "start": {"dateTime": "2026-11-20T01:00:00Z"}, "end": {"dateTime": "2026-11-20T02:00:00Z"}},
        {"summary": "휴일", "start": {"date": "2026-11-20"}, "end": {"date": "2026-11-21"}},
    ]
    busy = cal.busy("2026-11-20", "Asia/Seoul")
    params = [c for c in http.calls if c[0] == "GET"][0][2]["params"]
    assert params["timeMin"] == "2026-11-20T00:00:00+09:00" and params["timeMax"] == "2026-11-21T00:00:00+09:00" and params["singleEvents"] == "true"
    assert [e["summary"] for e in busy] == ["회의", "(제목 없음)", "휴일"]                 # 취소·한가함은 바쁜 시간이 아니다
    assert busy[0] == {"start": "2026-11-20T23:00:00+09:00", "end": "2026-11-21T00:00:00+09:00", "summary": "회의"}   # 그 도시의 현지 시각으로 바꾼다
    assert busy[2]["start"] == "2026-11-20T00:00:00+09:00" and busy[2]["end"] == "2026-11-21T00:00:00+09:00"


def test_busy_window_uses_the_real_day_length_on_a_dst_day(google):
    cal, http, _ = google
    cal.busy("2027-03-14", "America/New_York")                                        # 이 날은 23시간이다
    params = [c for c in http.calls if c[0] == "GET"][0][2]["params"]
    assert params["timeMin"] == "2027-03-14T00:00:00-05:00" and params["timeMax"] == "2027-03-15T00:00:00-04:00"


def test_insert_is_idempotent_per_raid_and_uses_a_valid_event_id(google):
    cal, http, _ = google
    first = cal.insert("Stranger Things", "2026-11-20T23:00:00+09:00", "2026-11-21T01:37:00+09:00", 7)
    second = cal.insert("Stranger Things", "2026-11-20T23:00:00+09:00", "2026-11-21T01:37:00+09:00", 7)
    assert first == {"event_id": "google-dbraid7", "created": True} and second == {"event_id": "google-dbraid7", "created": False}
    assert event_id(7) == "dbraid7" and all(c in "abcdefghijklmnopqrstuv0123456789" for c in event_id(7)) and len(event_id(7)) >= 5
    assert http.events["dbraid7"]["extendedProperties"]["private"] == {"dawnbreak_raid_id": "7"}


def test_deleted_event_is_revived_instead_of_being_reported_as_existing(google):
    cal, http, _ = google
    cal.insert("A", "2026-11-20T23:00:00+09:00", "2026-11-21T01:00:00+09:00", 3)
    http.events["dbraid3"]["status"] = "cancelled"                                      # 사용자가 Google 에서 지웠다
    assert cal.insert("A", "2026-11-20T23:00:00+09:00", "2026-11-21T01:00:00+09:00", 3)["created"] is True
    assert http.events["dbraid3"]["status"] == "confirmed"


def test_swapping_local_and_google_keeps_the_tool_output_shape(tmp_path, google):
    """로컬 구현체와 Google 구현체를 바꿔 끼워도 Tool 의 응답 모양(필드 이름)이 같다."""
    cal_g, http, _ = google
    db = str(tmp_path / "swap.db")
    store = RaidStore(db)
    saved_raid(store)
    http.items = [{"summary": "x", "start": {"dateTime": "2026-11-20T23:30:00+09:00"}, "end": {"dateTime": "2026-11-21T00:30:00+09:00"}}]
    shapes = []
    for provider in (LocalCalendar(db), cal_g):
        tools.set_calendar(provider, store)
        created = tools.run_tool("create_calendar_event", raid_id=1)
        busy = tools.run_tool("get_free_busy", date="2026-11-20", tz="Asia/Seoul")
        assert created["ok"] and busy["ok"]
        shapes.append((sorted(busy["data"]), sorted(busy["data"]["busy"][0]), sorted(created["data"])))
    assert shapes[0] == shapes[1]


def test_register_tool_still_takes_only_the_raid_id_with_google(tmp_path, google):
    cal, http, _ = google
    store = RaidStore(str(tmp_path / "r.db"))
    raid = saved_raid(store)
    tools.set_calendar(cal, store)
    res = tools.run_tool("create_calendar_event", raid_id=raid["id"])
    assert res["data"]["summary"] == "Stranger Things S1"                              # 제목·시각은 저장소(Raid)에서 읽었다
    posted = [c for c in http.calls if c[0] == "POST" and c[1] == API][0][2]["json"]
    assert posted["summary"] == "Stranger Things S1" and posted["start"]["dateTime"] == "2026-11-20T23:00:00+09:00"
    assert list(tools.TOOLS["create_calendar_event"]["parameters"]) == ["raid_id"]


def test_provider_is_selected_from_env_and_falls_back_with_a_reason():
    local = lambda path: "LOCAL"
    assert calendar_from_env({}, ":memory:", local) == ("LOCAL", None)
    assert calendar_from_env({"CALENDAR_PROVIDER": "local", "GOOGLE_CLIENT_ID": "x"}, ":memory:", local) == ("LOCAL", None)
    cal, note = calendar_from_env({"CALENDAR_PROVIDER": "google", "GOOGLE_CLIENT_ID": "x"}, ":memory:", local)
    assert cal == "LOCAL" and "GOOGLE_CLIENT_SECRET" in note and "GOOGLE_REDIRECT_URI" in note and "x" not in note.replace("GOOGLE", "").replace("SECRET", "").replace("REDIRECT", "")
    full = {"CALENDAR_PROVIDER": "Google", "GOOGLE_CLIENT_ID": "a", "GOOGLE_CLIENT_SECRET": "b", "GOOGLE_REDIRECT_URI": "http://x/cb"}
    cal, note = calendar_from_env(full, ":memory:", local)
    assert isinstance(cal, GoogleCalendar) and note is None


def test_app_starts_with_google_provider_and_reports_unconnected_as_upstream(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    for k, v in {"CALENDAR_PROVIDER": "google", "GOOGLE_CLIENT_ID": "a", "GOOGLE_CLIENT_SECRET": "b", "GOOGLE_REDIRECT_URI": "http://x/cb"}.items():
        monkeypatch.setenv(k, v)
    client = TestClient(create_app(str(tmp_path / "app.db"), llm=None))
    assert isinstance(tools._CAL["provider"], GoogleCalendar)
    assert tools.run_tool("get_free_busy", date="2026-11-20", tz="Asia/Seoul")["error"]["code"] == "UPSTREAM"   # 연결 전: '비어 있음'이 아니라 실패
    monkeypatch.undo()
    create_app(str(tmp_path / "app2.db"), llm=None)
    assert isinstance(tools._CAL["provider"], LocalCalendar)                                                      # 다음 앱은 기본(로컬)으로 돌아온다
