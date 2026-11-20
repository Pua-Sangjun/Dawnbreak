"""서버 발급 세션과 소유자 (세션 위조·타 세션 접근 방지).

- 소유자(owner): 이 브라우저. 서버가 비밀 토큰을 한 번 발급하고, 서버에는 SHA-256 해시만 둔다.
- 세션(session): 소유자가 연 탭 하나. id 는 서버가 발급하며 소유자에 묶여 있다. 클라이언트가 임의로 정한 id 는 인정하지 않는다.

한계: 인증 정보가 없는 로컬 앱이므로 같은 PC 의 다른 프로세스는 스스로 소유자를 발급받을 수 있다.
이 설계가 막는 것은 다른 웹사이트(CSRF)와 다른 소유자의 접근이다. 공개 배포에는 계정 인증이 따로 필요하다 (docs 참고).
"""

import hashlib
import secrets
import threading
from datetime import datetime, timezone

from .db import DB_PATH, open_db

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS owners(
        id TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sessions(
        id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, created_at TEXT NOT NULL, last_seen_at TEXT NOT NULL)""",
)
MAX_TOKEN_LEN = 200


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class SessionStore:
    def __init__(self, path=DB_PATH):
        self._db = open_db(path)
        self._lock = threading.Lock()
        with self._lock:
            for statement in SCHEMA:
                self._db.execute(statement)
            self._db.commit()

    def create_owner(self):
        """(owner_id, 토큰). 토큰은 이 반환값으로 한 번만 볼 수 있다 — 서버에는 해시만 남는다."""
        owner_id, token = f"o-{secrets.token_hex(6)}", secrets.token_urlsafe(32)
        with self._lock:
            self._db.execute("INSERT INTO owners(id, token_hash, created_at) VALUES(?,?,?)", (owner_id, _hash(token), _now()))
            self._db.commit()
        return owner_id, token

    def owner_for(self, token):
        if not token or len(token) > MAX_TOKEN_LEN:
            return None
        with self._lock:
            row = self._db.execute("SELECT id FROM owners WHERE token_hash=?", (_hash(token),)).fetchone()
        return row["id"] if row else None

    def issue_session(self, owner_id):
        now = _now()
        with self._lock:
            session_id = f"s-{secrets.token_hex(5)}"
            self._db.execute("INSERT INTO sessions(id, owner_id, created_at, last_seen_at) VALUES(?,?,?,?)",
                             (session_id, owner_id, now, now))
            self._db.commit()
        return session_id

    def owns(self, owner_id, session_id):
        with self._lock:
            row = self._db.execute("SELECT 1 FROM sessions WHERE id=? AND owner_id=?", (session_id, owner_id)).fetchone()
        return row is not None

    def touch(self, session_id):
        with self._lock:
            self._db.execute("UPDATE sessions SET last_seen_at=? WHERE id=?", (_now(), session_id))
            self._db.commit()

    def prune(self, cutoff_iso):
        """오래 쓰지 않은 세션 행을 지운다. 소유자 행은 남긴다(토큰이 살아 있는 브라우저가 계속 쓸 수 있게)."""
        with self._lock:
            n = self._db.execute("DELETE FROM sessions WHERE last_seen_at < ?", (cutoff_iso,)).rowcount
            self._db.commit()
        return n
