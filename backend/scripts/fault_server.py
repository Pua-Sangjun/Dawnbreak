"""화면 검증용 장애 주입 서버 (개발 도구). 실제 외부 API 앞에서 TVMaze 검색을 처음 N번 실패시켜 재계획 화면을 만든다.

    DAWNBREAK_DB=/tmp/qa.db .venv/bin/python -m scripts.fault_server --search-failures 2 --port 8000
"""

import argparse

import uvicorn

from app import http_client
from app.main import app
from scripts.verify_scenarios import FaultyHttp, search_fail

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--search-failures", type=int, default=2)
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    http_client.set_http(FaultyHttp(http_client.LiveHttp(), search_fail(args.search_failures)))
    uvicorn.run(app, port=args.port)
