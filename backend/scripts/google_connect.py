"""Google Calendar 연결 (F3023). 한 번 동의하면 refresh 토큰이 서버 DB 에 저장된다.

    .venv/bin/python -m scripts.google_connect            # 동의 창을 열고 연결한다 (서버(uvicorn)는 꺼 두어야 한다: 같은 포트로 콜백을 받는다)
    .venv/bin/python -m scripts.google_connect --smoke    # 연결 뒤 조회·등록·중복 등록·삭제를 실제 Google 에 대해 확인한다 (테스트 일정은 마지막에 지운다)

- 클라이언트 ID·비밀·리디렉션 URI 는 backend/.env 에서만 읽고 출력하지 않는다. 토큰도 출력하지 않는다.
"""

import argparse
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from dotenv import dotenv_values

from app.db import DB_PATH
from app.google_calendar import API, GoogleCalendar, NotAuthorized

ENV = Path(__file__).resolve().parents[1] / ".env"


def load():
    cfg = dotenv_values(ENV)
    missing = [k for k in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI") if not cfg.get(k)]
    if missing:
        sys.exit(f"backend/.env 에 {', '.join(missing)} 가 없습니다.")
    return GoogleCalendar(cfg["GOOGLE_CLIENT_ID"], cfg["GOOGLE_CLIENT_SECRET"], cfg["GOOGLE_REDIRECT_URI"], DB_PATH), cfg["GOOGLE_REDIRECT_URI"]


def connect(cal, redirect):
    target = urlparse(redirect)
    state, got = secrets.token_urlsafe(24), {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path != target.path:
                self.send_response(404); self.end_headers(); return
            q = parse_qs(url.query)
            got["code"] = (q.get("code") or [None])[0]
            got["ok"] = (q.get("state") or [None])[0] == state and bool(got["code"])  # state 가 다르면 받아들이지 않는다 (CSRF 방지)
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write("<p>연결되었습니다. 이 창을 닫아도 됩니다.</p>".encode() if got["ok"] else "<p>연결하지 못했습니다. 터미널을 확인하세요.</p>".encode())

        def log_message(self, *args):  # 요청 로그에 code 가 남지 않게 한다
            pass

    try:
        server = HTTPServer((target.hostname, target.port or 80), Handler)
    except OSError:
        sys.exit(f"{target.port} 포트를 쓸 수 없습니다. uvicorn 서버를 끄고 다시 실행하세요.")
    print("브라우저에서 Google 동의 창을 엽니다. (열리지 않으면 아래 주소를 복사해 여세요)")
    url = cal.authorize_url(state)
    print(url.split("&state=")[0].split("?")[0] + " (매개변수 생략)")
    webbrowser.open(url)
    server.timeout = 300
    server.handle_request()
    server.server_close()
    if not got.get("ok"):
        sys.exit("동의가 확인되지 않았습니다 (거절했거나 시간이 지났습니다).")
    try:
        cal.exchange_code(got["code"])
    except NotAuthorized as exc:
        sys.exit(f"연결 실패: {exc}")
    print("연결되었습니다. 토큰은 서버 DB 에 저장했습니다 (출력하지 않습니다).")


def smoke(cal):
    """실제 Google 에 대한 확인. 같은 Raid id 를 쓰는 테스트 일정을 만들고 마지막에 지운다."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    tz = "Asia/Seoul"
    start = (datetime.now(ZoneInfo(tz)) + timedelta(days=3)).replace(hour=2, minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=2)
    day, raid_id = start.date().isoformat(), 987654
    before = cal.busy(day, tz)
    first = cal.insert("DAWN BREAK 연동 확인(자동 삭제)", start.isoformat(), end.isoformat(), raid_id)
    second = cal.insert("DAWN BREAK 연동 확인(자동 삭제)", start.isoformat(), end.isoformat(), raid_id)
    after = cal.busy(day, tz)
    found = [e for e in after if e["summary"].startswith("DAWN BREAK 연동 확인")]
    res = cal._call("DELETE", f"{API}/dbraid{raid_id}")
    print({"조회_전_일정수": len(before), "첫_등록": first, "중복_등록": second, "조회_후_일정수": len(after), "테스트_일정_보임": len(found) == 1,
           "삭제_상태코드": res.status_code, "응답_모양": sorted(found[0]) if found else None})
    return first["created"] is True and second["created"] is False and len(found) == 1 and res.status_code in (200, 204)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    cal, redirect = load()
    if not cal.is_authorized():
        connect(cal, redirect)
    if args.smoke:
        sys.exit(0 if smoke(cal) else "확인 실패")
