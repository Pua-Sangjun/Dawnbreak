"""Google Calendar 구현체 (F3023). calendar_store.CalendarProvider 와 같은 두 메서드(busy, insert)를 같은 반환 모양으로 구현한다.

- 새 의존성 없이 requests 로 REST 를 부른다. 범위(scope)는 일정 읽기·쓰기만(calendar.events).
- 토큰은 서버 DB 에만 둔다(google_oauth 표). 화면·로그·Tool 응답에 토큰이나 오류 상세를 내보내지 않는다 (예외는 Tool 이 UPSTREAM 실패로 바꾼다).
- 등록은 Raid 식별자로 만든 일정 id(dbraid<raid_id>)를 써서 같은 Raid 는 한 번만 등록된다 (Google 이 중복 id 를 409 로 거절).
- 로그인 동의는 scripts/google_connect.py 가 한 번 처리한다. 이 모듈은 코드 교환(exchange_code)과 토큰 갱신만 안다.
"""

import threading
import time
from datetime import datetime, time as clock_time, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests

from .db import DB_PATH, open_db

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPE = "https://www.googleapis.com/auth/calendar.events"
TIMEOUT = 10
SCHEMA = """CREATE TABLE IF NOT EXISTS google_oauth(
    id INTEGER PRIMARY KEY CHECK (id = 1), refresh_token TEXT NOT NULL, access_token TEXT, expires_at REAL)"""


class NotAuthorized(Exception):
    """아직 Google 계정에 동의하지 않았거나 토큰이 취소·만료되었다 (scripts/google_connect.py 로 다시 연결)."""


def event_id(raid_id):
    return f"dbraid{int(raid_id)}"  # Google 사용자 지정 id 는 a-v, 0-9 만 허용하고 5자 이상이다


class GoogleCalendar:
    def __init__(self, client_id, client_secret, redirect_uri, path=DB_PATH, http=requests, now=time.time):
        self._id, self._secret, self._redirect = client_id, client_secret, redirect_uri
        self._http, self._now = http, now
        self._db = open_db(path)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(SCHEMA)
            self._db.commit()

    # ---- OAuth ----
    def authorize_url(self, state):
        query = {"client_id": self._id, "redirect_uri": self._redirect, "response_type": "code", "scope": SCOPE,
                 "access_type": "offline", "prompt": "consent", "state": state}
        return f"{AUTH_URL}?{urlencode(query)}"

    def exchange_code(self, code):
        body = self._token_request({"grant_type": "authorization_code", "code": code, "redirect_uri": self._redirect})
        if not body.get("refresh_token"):
            raise NotAuthorized("refresh token 을 받지 못했습니다 (prompt=consent 로 다시 동의해야 합니다)")
        self._save(body["refresh_token"], body.get("access_token"), body.get("expires_in"))

    def is_authorized(self):
        with self._lock:
            return self._db.execute("SELECT 1 FROM google_oauth WHERE id=1").fetchone() is not None

    def _token_request(self, fields):
        res = self._http.post(TOKEN_URL, data={**fields, "client_id": self._id, "client_secret": self._secret}, timeout=TIMEOUT)
        if res.status_code != 200:
            raise NotAuthorized(f"토큰 요청 실패 {res.status_code}")  # 응답 본문(오류 상세)은 담지 않는다
        return res.json()

    def _save(self, refresh, access, expires_in):
        expires_at = self._now() + float(expires_in or 0)
        with self._lock:
            self._db.execute("INSERT INTO google_oauth(id, refresh_token, access_token, expires_at) VALUES(1,?,?,?) "
                             "ON CONFLICT(id) DO UPDATE SET refresh_token=excluded.refresh_token, access_token=excluded.access_token, expires_at=excluded.expires_at",
                             (refresh, access, expires_at))
            self._db.commit()

    def _access_token(self):
        with self._lock:
            row = self._db.execute("SELECT refresh_token, access_token, expires_at FROM google_oauth WHERE id=1").fetchone()
        if row is None:
            raise NotAuthorized("Google 계정이 연결되지 않았습니다")
        if row["access_token"] and row["expires_at"] and row["expires_at"] > self._now() + 60:
            return row["access_token"]
        body = self._token_request({"grant_type": "refresh_token", "refresh_token": row["refresh_token"]})
        self._save(row["refresh_token"], body.get("access_token"), body.get("expires_in"))
        return body["access_token"]

    def _call(self, method, url, **kwargs):
        headers = {"Authorization": f"Bearer {self._access_token()}"}
        return self._http.request(method, url, headers=headers, timeout=TIMEOUT, **kwargs)

    # ---- CalendarProvider ----
    def busy(self, day, tz):
        zone = ZoneInfo(tz)
        first = datetime.fromisoformat(day).date()
        begin = datetime.combine(first, clock_time.min, zone)
        end = datetime.combine(first + timedelta(days=1), clock_time.min, zone)  # 현지 자정~자정 (일광절약 날도 실제 구간)
        res = self._call("GET", API, params={"timeMin": begin.isoformat(), "timeMax": end.isoformat(), "singleEvents": "true",
                                             "orderBy": "startTime", "maxResults": 250})
        res.raise_for_status()
        out = []
        for item in res.json().get("items", []):
            if item.get("status") == "cancelled" or item.get("transparency") == "transparent":
                continue  # 취소됐거나 '한가함'으로 표시한 일정은 바쁜 시간이 아니다
            start, finish = self._bounds(item, zone)
            if start is not None:
                out.append({"start": start.isoformat(), "end": finish.isoformat(), "summary": item.get("summary") or "(제목 없음)"})
        return out

    @staticmethod
    def _bounds(item, zone):
        def parse(part):
            if "dateTime" in part:
                return datetime.fromisoformat(part["dateTime"].replace("Z", "+00:00")).astimezone(zone)
            if "date" in part:  # 종일 일정: 그 도시의 현지 자정
                return datetime.combine(datetime.fromisoformat(part["date"]).date(), clock_time.min, zone)
            return None
        start, finish = parse(item.get("start") or {}), parse(item.get("end") or {})
        return (start, finish) if start is not None and finish is not None else (None, None)

    def insert(self, summary, start, end, raid_id):
        eid = event_id(raid_id)
        body = {"id": eid, "summary": summary, "start": {"dateTime": start}, "end": {"dateTime": end},
                "extendedProperties": {"private": {"dawnbreak_raid_id": str(int(raid_id))}}}
        res = self._call("POST", API, json=body)
        if res.status_code == 409:  # 같은 id 가 이미 있다: 살아 있으면 이미 등록된 것, 지워진(cancelled) 일정이면 되살린다
            current = self._call("GET", f"{API}/{eid}")
            current.raise_for_status()
            if current.json().get("status") == "cancelled":
                revived = self._call("PUT", f"{API}/{eid}", json=body)
                revived.raise_for_status()
                return {"event_id": f"google-{eid}", "created": True}
            return {"event_id": f"google-{eid}", "created": False}
        res.raise_for_status()
        return {"event_id": f"google-{res.json().get('id', eid)}", "created": True}


def calendar_from_env(env, path, local_factory):
    """CALENDAR_PROVIDER=google 이고 자격 증명이 모두 있으면 Google 구현체, 아니면 로컬 구현체. 설정이 모자라면 로컬로 돌아가며 이유를 돌려준다."""
    if env.get("CALENDAR_PROVIDER", "local").strip().lower() != "google":
        return local_factory(path), None
    keys = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI")
    missing = [k for k in keys if not env.get(k, "").strip()]
    if missing:
        return local_factory(path), f"CALENDAR_PROVIDER=google 이지만 {', '.join(missing)} 가 비어 있어 로컬 일정 저장소를 씁니다"
    return GoogleCalendar(env["GOOGLE_CLIENT_ID"].strip(), env["GOOGLE_CLIENT_SECRET"].strip(), env["GOOGLE_REDIRECT_URI"].strip(), path), None
