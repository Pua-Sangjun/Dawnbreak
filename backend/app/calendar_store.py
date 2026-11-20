"""일정 저장소 (F3023). 일정 조회·등록 Tool 은 이 인터페이스만 안다. 구현체를 바꿔 끼워도 Tool 의 입출력은 그대로다.

CalendarProvider 가 가져야 하는 두 메서드 (반환 모양이 같으면 어떤 구현체든 교체할 수 있다):
    busy(day, tz)                           -> [{"start": ISO(tz), "end": ISO(tz), "summary": str}]   # 그 도시 현지 날짜와 겹치는 일정
    insert(summary, start, end, raid_id)    -> {"event_id": str, "created": bool}                    # 같은 Raid 는 한 번만 등록한다

LocalCalendar 는 SQLite 로 구현한 로컬 저장소다. Google Calendar 구현체는 OAuth 자격 증명이 필요해 이 프로젝트에는 없다(미구현).
일정은 Raid 와 같은 정책으로 소유자별로 나누지 않는다(단일 사용자 데이터).
"""

import threading
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .db import DB_PATH, open_db

SCHEMA = """CREATE TABLE IF NOT EXISTS calendar_events(
    id INTEGER PRIMARY KEY AUTOINCREMENT, raid_id INTEGER UNIQUE, summary TEXT NOT NULL,
    start_utc INTEGER NOT NULL, end_utc INTEGER NOT NULL, created_at TEXT NOT NULL)"""


class LocalCalendar:
    def __init__(self, path=DB_PATH):
        self._db = open_db(path)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(SCHEMA)
            self._db.commit()

    def busy(self, day, tz):
        zone = ZoneInfo(tz)
        first = datetime.fromisoformat(day).date()
        begin = datetime.combine(first, time.min, zone)
        end = datetime.combine(first + timedelta(days=1), time.min, zone)  # 현지 자정~자정 (일광절약 날도 실제 구간으로 계산된다)
        with self._lock:
            rows = self._db.execute("SELECT summary, start_utc, end_utc FROM calendar_events WHERE start_utc < ? AND end_utc > ? ORDER BY start_utc",
                                    (int(end.timestamp()), int(begin.timestamp()))).fetchall()
        return [{"start": datetime.fromtimestamp(r["start_utc"], zone).isoformat(), "end": datetime.fromtimestamp(r["end_utc"], zone).isoformat(),
                 "summary": r["summary"]} for r in rows]

    def insert(self, summary, start, end, raid_id):
        with self._lock:
            row = self._db.execute("SELECT id FROM calendar_events WHERE raid_id=?", (raid_id,)).fetchone()
            if row:
                return {"event_id": f"local-{row['id']}", "created": False}
            cur = self._db.execute("INSERT INTO calendar_events(raid_id, summary, start_utc, end_utc, created_at) VALUES(?,?,?,?,?)",
                                   (raid_id, summary, int(datetime.fromisoformat(start).timestamp()), int(datetime.fromisoformat(end).timestamp()),
                                    datetime.now(timezone.utc).isoformat(timespec="seconds")))
            self._db.commit()
            return {"event_id": f"local-{cur.lastrowid}", "created": True}
