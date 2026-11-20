"""로깅 Agent (F3013, F3014): 이벤트를 받는 즉시 SQLite 에 그대로 저장한다. LLM 은 쓰지 않는다.

수정 기능은 일부러 없다 — 기록을 고칠 수 있으면 관찰의 의미가 사라진다.
조회·삭제는 소유자(owner_id) 범위로 한정할 수 있고, 오래된 이벤트는 보관 정책에 따라 정리한다(Raid 데이터는 건드리지 않는다).
"""

import json
import os
import threading
from datetime import datetime, timedelta, timezone

from .db import DB_PATH, open_db

SCHEMA = """CREATE TABLE IF NOT EXISTS events(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL, owner_id TEXT, request_id TEXT, ts TEXT NOT NULL,
    level TEXT NOT NULL, source TEXT, event TEXT NOT NULL,
    message TEXT, duration_ms INTEGER, payload TEXT)"""

DEFAULT_RETENTION_DAYS = 30
DEFAULT_MAX_EVENTS = 50_000
PRUNE_EVERY = 500  # 이 만큼 쓸 때마다 한 번 정리한다

_ANY = object()  # 소유자 범위를 지정하지 않음(서버 내부용). API 는 항상 소유자를 넘긴다.


def _env_int(name, default, minimum):
    try:
        value = int(os.getenv(name, ""))
    except ValueError:
        return default
    return value if value >= minimum else default  # 잘못된 설정은 무시하고 기본값을 쓴다


def retention_from_env():
    return (_env_int("DAWNBREAK_LOG_RETENTION_DAYS", DEFAULT_RETENTION_DAYS, 1),
            _env_int("DAWNBREAK_LOG_MAX_EVENTS", DEFAULT_MAX_EVENTS, 100))


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")  # 이벤트 ts 와 같은 형식이라 문자열로 비교된다


class LoggingAgent:
    def __init__(self, path=DB_PATH, retention_days=None, max_events=None):
        env_days, env_max = retention_from_env()
        self.retention_days = retention_days or env_days
        self.max_events = max_events or env_max
        self.last_prune = None
        self._since_prune = 0
        # shortcut: 연결 하나를 락으로 공유한다. 쓰기가 많아지면 요청마다 연결을 여는 방식으로 바꾼다.
        self._db = open_db(path)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(SCHEMA)
            # 이전 버전(소유자 열 없음)의 DB 를 지우지 않고 열을 더해 이어서 쓴다
            if "owner_id" not in {r["name"] for r in self._db.execute("PRAGMA table_info(events)")}:
                self._db.execute("ALTER TABLE events ADD COLUMN owner_id TEXT")
            self._db.execute("CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, id)")
            self._db.execute("CREATE INDEX IF NOT EXISTS idx_events_owner ON events(owner_id, session_id)")
            self._db.execute("CREATE INDEX IF NOT EXISTS idx_events_kind_ts ON events(event, ts)")
            self._db.commit()

    # ---- 쓰기 ----

    def on_event(self, m):
        with self._lock:
            self._db.execute(
                "INSERT INTO events(session_id, owner_id, request_id, ts, level, source, event, message, duration_ms, payload)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (m["session_id"], m.get("owner_id"), m["request_id"], m["ts"], m["level"], m["source"], m["event"],
                 m["message"], m["duration_ms"], json.dumps(m["payload"], ensure_ascii=False, default=str)),
            )
            self._db.commit()
            self._since_prune += 1
            if self._since_prune >= PRUNE_EVERY:
                self._since_prune = 0
                self._prune_locked(datetime.now(timezone.utc))

    # ---- 보관 정책 ----

    def prune(self, now=None, max_age_days=None, max_events=None):
        """보관 기간(기본 30일)을 넘긴 이벤트를 지우고, 최대 건수(기본 5만)를 넘으면 오래된 것부터 더 지운다."""
        with self._lock:
            return self._prune_locked(now or datetime.now(timezone.utc), max_age_days, max_events)

    def _prune_locked(self, now, max_age_days=None, max_events=None):
        days = max_age_days or self.retention_days
        limit = max_events or self.max_events
        cutoff = _iso(now - timedelta(days=days))
        by_age = self._db.execute("DELETE FROM events WHERE ts < ?", (cutoff,)).rowcount  # 정확히 cutoff 인 이벤트는 남긴다
        total = self._db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        by_count = 0
        if total > limit:
            by_count = self._db.execute(
                "DELETE FROM events WHERE id IN (SELECT id FROM events ORDER BY id ASC LIMIT ?)", (total - limit,)).rowcount
        self._db.commit()
        self.last_prune = {"at": _iso(now), "cutoff": cutoff, "deleted_by_age": by_age, "deleted_by_count": by_count,
                           "remaining": total - by_count, "max_age_days": days, "max_events": limit}
        return self.last_prune

    def stats(self):
        with self._lock:
            n, oldest, newest = self._db.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM events").fetchone()
        return {"events": n, "oldest_at": oldest, "newest_at": newest}

    def retention_info(self):
        return {"max_age_days": self.retention_days, "max_events": self.max_events, "last_prune": self.last_prune, **self.stats()}

    # ---- 조회 (Mission Log, 소유자 범위) ----

    @staticmethod
    def _owner(owner_id):
        if owner_id is _ANY:
            return "", ()
        return ("AND owner_id IS NULL", ()) if owner_id is None else ("AND owner_id = ?", (owner_id,))

    def sessions(self, owner_id=_ANY):
        clause, params = self._owner(owner_id)
        q = ("SELECT session_id, COUNT(*), MIN(ts), SUM(level='WARN'), SUM(level='ERROR') FROM events "
             f"WHERE 1=1 {clause} GROUP BY session_id ORDER BY MIN(ts) DESC")
        with self._lock:
            rows = self._db.execute(q, params).fetchall()
        return [{"session_id": s, "events": n, "started_at": t, "warnings": w or 0, "errors": e or 0}
                for s, n, t, w, e in rows]

    def session(self, session_id, owner_id=_ANY):
        clause, params = self._owner(owner_id)
        q = ("SELECT id, request_id, ts, level, source, event, message, duration_ms, payload "
             f"FROM events WHERE session_id=? {clause} ORDER BY id")
        with self._lock:
            rows = self._db.execute(q, (session_id, *params)).fetchall()
        return [{"id": i, "request_id": r, "timestamp": t, "level": lv, "source": src, "event": ev,
                 "message": msg, "duration_ms": d, "payload": json.loads(p) if p else {}}
                for i, r, t, lv, src, ev, msg, d, p in rows]

    def delete(self, session_id, owner_id=_ANY):
        clause, params = self._owner(owner_id)
        with self._lock:
            cur = self._db.execute(f"DELETE FROM events WHERE session_id=? {clause}", (session_id, *params))
            self._db.commit()
        return cur.rowcount > 0

    # ---- 집계용 조회 (System Monitor — 전체 이벤트, 개별 기록은 돌려주지 않는다) ----

    def api_requests(self, since_iso):
        q = "SELECT ts, source, duration_ms, message, payload FROM events WHERE event='api.request' AND ts >= ? ORDER BY ts"
        with self._lock:
            rows = self._db.execute(q, (since_iso,)).fetchall()
        out = []
        for r in rows:
            payload = json.loads(r["payload"]) if r["payload"] else {}
            out.append({"ts": r["ts"], "source": r["source"], "duration_ms": r["duration_ms"],
                        "message": r["message"], "status": payload.get("status")})
        return out

    def tool_events(self, since_iso):
        q = ("SELECT request_id, ts, source, event, payload FROM events "
             "WHERE event IN ('tool.call','tool.result') AND ts >= ? ORDER BY id")
        with self._lock:
            rows = self._db.execute(q, (since_iso,)).fetchall()
        return [{"request_id": r["request_id"], "ts": r["ts"], "tool": r["source"], "event": r["event"],
                 "payload": json.loads(r["payload"]) if r["payload"] else {}} for r in rows]

    def run_events(self, run_id):
        """한 Agent 실행이 남긴 이벤트 (발행 순서). 로깅 Agent 의 검증과 진단이 근거로 쓴다."""
        q = ("SELECT event, source, ts, duration_ms, payload FROM events "
             "WHERE json_extract(payload, '$.run_id') = ? ORDER BY id")
        with self._lock:
            rows = self._db.execute(q, (run_id,)).fetchall()
        return [{"event": r["event"], "source": r["source"], "ts": r["ts"], "duration_ms": r["duration_ms"],
                 "payload": json.loads(r["payload"]) if r["payload"] else {}} for r in rows]

    def agent_events(self, since_iso):
        """Monitor 가 Agent 규칙을 평가할 근거: 실행 종료·재계획·차단(guard)·LLM 호출 이벤트만."""
        q = ("SELECT request_id, ts, event, duration_ms, payload FROM events "
             "WHERE event IN ('agent.run.end','agent.replan','agent.guard','agent.diagnosis','llm.call') AND ts >= ? ORDER BY id")
        with self._lock:
            rows = self._db.execute(q, (since_iso,)).fetchall()
        return [{"request_id": r["request_id"], "ts": r["ts"], "event": r["event"], "duration_ms": r["duration_ms"],
                 "payload": json.loads(r["payload"]) if r["payload"] else {}} for r in rows]

    def agent_event_count(self, since_iso):
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM events WHERE event LIKE 'agent.%' AND ts >= ?",
                                    (since_iso,)).fetchone()[0]
