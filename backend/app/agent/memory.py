"""대화 맥락 (F3010). 세션별로 '확정된 조건'과 '대화 기록(요약 카드 포함)'을 보관한다.

- Tool 의 원본 응답은 보관하지 않는다 (PDF: 원본은 보관하지 않고 요약만 남긴다).
- 키는 (소유자, 세션)이다. 다른 소유자의 대화는 보이지 않는다.
- 대화 기록(messages)은 서버 프로세스 메모리에만 있다. 재시작하면 사라지고, 세션이 100개를 넘으면 가장 오래 안 쓴 것부터 버린다.
- '조건'(작품 이름·도시 이름·시즌·회차·날짜·시작 시각)만 SQLite 에 영속화한다 → 서버를 재시작해도 후속 질문("그럼 2시에 시작하면?")이 이어진다.
    · 메시지 원문, Tool 응답, 해석 결과(resolved)는 저장하지 않는다. 재시작 뒤에는 Tool 로 다시 확인한다.
    · 읽을 때 sanitize_conditions 로 다시 검증한다. 형식이 틀린 값은 버린다.
    · 마지막으로 쓴 지 ttl_hours(기본 168시간=7일)가 지나면 삭제한다. DELETE /api/chat/history 는 즉시 삭제한다.
"""

import copy
import json
import threading
from collections import OrderedDict
from datetime import datetime, timedelta, timezone

from ..db import open_db
from .analyzer import sanitize_conditions
from .schemas import MAX_TURNS


def _now():
    return datetime.now(timezone.utc)


class ConversationStore:
    def __init__(self, max_sessions=100, db_path=None, ttl_hours=168):
        self._data = OrderedDict()
        self._max = max_sessions
        self._lock = threading.Lock()
        self._counter = 0
        self._ttl = timedelta(hours=ttl_hours)
        self._db = None
        if db_path is not None:
            self._db = open_db(db_path)
            with self._lock:
                self._db.execute("CREATE TABLE IF NOT EXISTS agent_context (owner_id TEXT NOT NULL, session_id TEXT NOT NULL, "
                                 "conditions TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (owner_id, session_id))")
                self._db.commit()
            self.prune()

    @staticmethod
    def _blank():
        return {"conditions": {}, "resolved": {}, "messages": []}

    # ---- 영속화 (조건만) ----

    def prune(self):
        """만료된 조건을 지운다. 지운 개수를 돌려준다."""
        if self._db is None:
            return 0
        cutoff = (_now() - self._ttl).isoformat(timespec="seconds")
        with self._lock:
            cur = self._db.execute("DELETE FROM agent_context WHERE updated_at < ?", (cutoff,))
            self._db.commit()
        return cur.rowcount

    def _load(self, owner_id, session_id):
        if self._db is None:
            return {}
        cutoff = (_now() - self._ttl).isoformat(timespec="seconds")
        row = self._db.execute("SELECT conditions FROM agent_context WHERE owner_id=? AND session_id=? AND updated_at >= ?", (owner_id, session_id, cutoff)).fetchone()
        try:
            return sanitize_conditions(json.loads(row["conditions"])) if row else {}
        except (ValueError, TypeError):
            return {}

    def _persist(self, owner_id, session_id, conditions):
        if self._db is None:
            return
        clean_conditions = sanitize_conditions(conditions)
        self._db.execute("INSERT INTO agent_context(owner_id, session_id, conditions, updated_at) VALUES(?,?,?,?) "
                         "ON CONFLICT(owner_id, session_id) DO UPDATE SET conditions=excluded.conditions, updated_at=excluded.updated_at",
                         (owner_id, session_id, json.dumps(clean_conditions, ensure_ascii=False), _now().isoformat(timespec="seconds")))
        self._db.commit()

    # ---- 조회·저장 ----

    def get(self, owner_id, session_id):
        with self._lock:
            entry = self._data.get((owner_id, session_id))
            if entry is None:
                conditions = self._load(owner_id, session_id)
                if not conditions:
                    return self._blank()
                entry = {**self._blank(), "conditions": conditions}  # 재시작 뒤: 조건만 돌아오고 해석 결과·대화 기록은 비어 있다
            else:
                self._data.move_to_end((owner_id, session_id))
            return copy.deepcopy(entry)

    def messages(self, owner_id, session_id):
        return self.get(owner_id, session_id)["messages"]

    def save(self, owner_id, session_id, conditions, resolved, messages):
        """messages: 이번 턴에 더할 [{role, text, card, kind, run_id}]. id 와 시각은 여기서 붙인다."""
        with self._lock:
            entry = self._data.get((owner_id, session_id))
            if entry is None:
                entry = self._data.setdefault((owner_id, session_id), self._blank())
            entry["conditions"], entry["resolved"] = copy.deepcopy(conditions), copy.deepcopy(resolved)
            for message in messages:
                self._counter += 1
                entry["messages"].append({"id": f"m-{self._counter}", "at": _now().isoformat(timespec="seconds"), **copy.deepcopy(message)})
            del entry["messages"][: max(0, len(entry["messages"]) - MAX_TURNS * 2)]  # 오래된 대화부터 버린다
            self._data.move_to_end((owner_id, session_id))
            while len(self._data) > self._max:
                self._data.popitem(last=False)
            self._persist(owner_id, session_id, conditions)
            self._prune_locked()

    def _prune_locked(self):
        if self._db is not None:
            cutoff = (_now() - self._ttl).isoformat(timespec="seconds")
            self._db.execute("DELETE FROM agent_context WHERE updated_at < ?", (cutoff,))
            self._db.commit()

    def reset(self, owner_id, session_id):
        with self._lock:
            existed = self._data.pop((owner_id, session_id), None) is not None
            if self._db is not None:
                cur = self._db.execute("DELETE FROM agent_context WHERE owner_id=? AND session_id=?", (owner_id, session_id))
                self._db.commit()
                existed = existed or cur.rowcount > 0
            return existed
