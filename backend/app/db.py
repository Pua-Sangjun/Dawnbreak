"""SQLite 연결. 로그와 Raid 저장소가 같은 파일을 쓴다.

실행 DB 와 테스트 DB 는 DAWNBREAK_DB 환경 변수로 분리한다 (테스트는 ":memory:" 또는 임시 파일).
이 프로젝트의 코드는 DB 파일을 삭제하지 않는다.
"""

import os
import sqlite3
from pathlib import Path

# dawnbreak/data/dawnbreak.db (*.db 는 .gitignore 대상)
DB_PATH = os.getenv("DAWNBREAK_DB") or str(Path(__file__).resolve().parents[2] / "data" / "dawnbreak.db")


def open_db(path):
    memory = str(path) == ":memory:"
    if not memory:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, check_same_thread=False, timeout=10)
    db.row_factory = sqlite3.Row
    if not memory:
        db.execute("PRAGMA journal_mode=WAL")  # 로그 쓰기와 Raid 쓰기가 서로 막지 않게
    return db
