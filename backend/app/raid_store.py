"""Raid 저장소 (F3015, F3016). 판정 결과는 저장 시점의 스냅샷이고, 수정하면 서버가 다시 계산해 덮어쓴다.

겹침은 UTC 순간(instant) 구간으로 비교한다 — 시간대가 달라도, 자정을 넘어도 정확하다.
저장은 겹쳐도 막지 않고, 겹치는 Raid 를 결과와 함께 알려준다 (F3015).
"""

import json
import threading
from datetime import datetime, timezone

from .db import DB_PATH, open_db

SCHEMA = """CREATE TABLE IF NOT EXISTS raids(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, show_id INTEGER, area TEXT NOT NULL, lat REAL, lon REAL, tz TEXT NOT NULL,
    date TEXT NOT NULL, start TEXT NOT NULL,
    start_utc INTEGER NOT NULL, finish_utc INTEGER NOT NULL,
    data TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"""

SUMMARY_COLUMNS = "id, title, start_utc, finish_utc"


def _epoch(iso):
    return int(datetime.fromisoformat(iso).timestamp())


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _raid(row):
    data = json.loads(row["data"])
    return {"id": row["id"], "title": row["title"], "show_id": row["show_id"], "area": row["area"],
            "lat": row["lat"], "lon": row["lon"], "tz": row["tz"], "date": row["date"], "start": row["start"],
            "episodes": data["episodes"], "analysis": data["analysis"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


class RaidStore:
    def __init__(self, path=DB_PATH):
        self._db = open_db(path)
        self._lock = threading.Lock()
        with self._lock:
            self._db.execute(SCHEMA)
            self._db.commit()

    @staticmethod
    def _values(fields, analysis):
        """fields: 사용자가 정한 값(title, show_id, area, lat, lon, date, start, episodes). analysis: judge 결과."""
        place = analysis["place"]
        data = json.dumps({"episodes": fields["episodes"], "analysis": analysis}, ensure_ascii=False)
        return (fields["title"], fields.get("show_id"), fields["area"], place["lat"], place["lon"], place["tz"],
                fields["date"], fields["start"], _epoch(analysis["start_at"]), _epoch(analysis["finish_at"]), data)

    def overlaps(self, start_utc, finish_utc, exclude_id=None):
        with self._lock:
            rows = self._db.execute(
                f"SELECT {SUMMARY_COLUMNS} FROM raids WHERE start_utc < ? AND finish_utc > ? AND id IS NOT ?",
                (finish_utc, start_utc, exclude_id)).fetchall()
        return [{"id": r["id"], "title": r["title"]} for r in rows]

    def create(self, fields, analysis):
        now = _now()
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO raids(title, show_id, area, lat, lon, tz, date, start, start_utc, finish_utc, data, "
                "created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (*self._values(fields, analysis), now, now))
            self._db.commit()
            raid_id = cur.lastrowid
        return self.get(raid_id), self.overlaps(_epoch(analysis["start_at"]), _epoch(analysis["finish_at"]), raid_id)

    def update(self, raid_id, fields, analysis):
        with self._lock:
            cur = self._db.execute(
                "UPDATE raids SET title=?, show_id=?, area=?, lat=?, lon=?, tz=?, date=?, start=?, start_utc=?, "
                "finish_utc=?, data=?, updated_at=? WHERE id=?",
                (*self._values(fields, analysis), _now(), raid_id))
            self._db.commit()
            if cur.rowcount == 0:
                return None, []
        return self.get(raid_id), self.overlaps(_epoch(analysis["start_at"]), _epoch(analysis["finish_at"]), raid_id)

    def get(self, raid_id):
        with self._lock:
            row = self._db.execute("SELECT * FROM raids WHERE id=?", (raid_id,)).fetchone()
        return _raid(row) if row else None

    def list(self):
        """시작 시각이 늦은 순서. 각 항목에 겹치는 Raid id 목록(overlap_ids)을 붙인다."""
        with self._lock:
            rows = self._db.execute("SELECT * FROM raids ORDER BY start_utc DESC, id DESC").fetchall()
        raids = [(_raid(r), r["start_utc"], r["finish_utc"]) for r in rows]
        result = []
        for raid, start, finish in raids:
            raid["overlap_ids"] = sorted(o["id"] for o, s, f in raids if o["id"] != raid["id"] and s < finish and start < f)
            result.append(raid)
        return result

    def delete(self, raid_id):
        with self._lock:
            cur = self._db.execute("DELETE FROM raids WHERE id=?", (raid_id,))
            self._db.commit()
        return cur.rowcount > 0
