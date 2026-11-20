"""이벤트 발행/구독 (F3012). 발행하는 쪽은 누가 듣는지 모른다.

구독자가 하나도 없어도 발행은 정상 동작하고, 구독자가 예외를 던져도 발행자에게 전파되지 않는다.
이벤트에는 자격 증명(키·토큰·비밀번호 등)이 남지 않는다 — 발행 시점에 마스킹한다.
"""

import re
import uuid
from contextvars import ContextVar
from datetime import datetime, timezone

# 요청 하나가 시작될 때 main.py 의 미들웨어가 채운다. 발행 코드가 인자로 들고 다니지 않아도 되게 한다.
current_session = ContextVar("dawnbreak_session", default="-")
current_request = ContextVar("dawnbreak_request", default="-")
current_owner = ContextVar("dawnbreak_owner", default=None)  # 서버가 검증한 소유자 id (없으면 None)
current_run = ContextVar("dawnbreak_run", default=None)  # 실행 중인 Agent run id (없으면 None)

REDACTED = "[REDACTED]"
_SECRET_KEY = re.compile(r"api[_-]?key|token|secret|authorization|password|passwd|cookie|credential", re.I)
# 값 안에 섞여 들어온 흔한 자격 증명 모양 (Bearer 토큰, sk-… 키)
_SECRET_VALUE = re.compile(r"(Bearer\s+)\S+|sk-[A-Za-z0-9_\-]{16,}", re.I)


def redact(value):
    """payload 의 자격 증명을 가린다. 키 이름이 의심스러우면 값 전체를, 문자열 값은 토큰 모양만 가린다."""
    if isinstance(value, dict):
        return {k: REDACTED if _SECRET_KEY.search(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _SECRET_VALUE.sub(lambda m: (m.group(1) or "") + REDACTED, value)
    return value


class EventBus:
    def __init__(self):
        self._subscribers = []

    def subscribe(self, fn):
        self._subscribers.append(fn)

    def publish(self, event, *, level="INFO", source="", message="", duration_ms=None, **payload):
        run_id = current_run.get()
        if run_id and "run_id" not in payload:
            payload["run_id"] = run_id  # Agent 실행 안에서 일어난 일이라는 표시 (Monitor 가 실행 단위로 묶는다)
        msg = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "session_id": current_session.get(),
            "owner_id": current_owner.get(),
            "request_id": current_request.get(),
            "level": level,
            "source": source,
            "event": event,
            "message": redact(message),
            "duration_ms": duration_ms,
            "payload": redact(payload),
        }
        for fn in list(self._subscribers):
            try:
                fn(msg)
            except Exception:  # 로그 저장이 실패해도 본 흐름은 계속된다 (F3013)
                pass
        return msg


def new_id():
    return uuid.uuid4().hex[:8]


bus = EventBus()
