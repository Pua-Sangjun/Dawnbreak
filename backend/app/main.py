"""DAWN BREAK 백엔드 진입점 (DUSK PROTOCOL)."""

import os
import re

from dotenv import load_dotenv
from fastapi import FastAPI

from .agent.graph import Agent, make_finish
from .agent.llm import llm_from_env
from .agent.memory import ConversationStore
from .agent.runs import RunManager
from .api import calendar, chat, intel, logs, monitor, raid, raids, session
from .db import DB_PATH
from .events import bus, current_owner, current_request, current_session, new_id
from .logging_agent import LoggingAgent
from .calendar_store import LocalCalendar
from .google_calendar import calendar_from_env
from .raid_store import RaidStore
from .tools import set_calendar
from .session_store import SessionStore

load_dotenv()

_SESSION_OK = re.compile(r"[A-Za-z0-9_-]{1,64}")


class SessionMiddleware:
    """요청마다 소유자·세션을 '서버가' 정한다. 클라이언트가 보낸 값은 검증을 통과해야만 쓴다.

    - X-Owner-Token 이 서버가 발급한 것이면 소유자가 확인된다 (아니면 소유자 없음).
    - X-Session-Id 는 확인된 소유자가 가진 세션일 때만 인정한다. 그 밖(위조·남의 세션)은 새 id 로 바꿔서 기록한다.
    """

    def __init__(self, app, store):
        self.app = app
        self.store = store

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        # shortcut: 작은 SQLite 조회를 이벤트 루프에서 바로 한다. 요청이 많아지면 스레드풀로 옮긴다.
        owner = self.store.owner_for(headers.get("x-owner-token", ""))
        claimed = headers.get("x-session-id", "")
        if owner and _SESSION_OK.fullmatch(claimed) and self.store.owns(owner, claimed):
            session_id = claimed
        else:
            session_id = f"s-{new_id()}" if owner else f"anon-{new_id()}"
        tokens = (current_session.set(session_id), current_request.set(new_id()), current_owner.set(owner))
        try:
            await self.app(scope, receive, send)
        finally:
            for var, token in zip((current_session, current_request, current_owner), tokens):
                var.reset(token)


def create_app(db_path=DB_PATH, llm=None, sleep=None, worker_llm=None, verifier=None, explain=None):
    """llm: 테스트가 가짜 LLM 을 넣는 자리. 없으면 backend/.env 의 GMS 설정으로 만들고, 설정이 없으면 대화만 비활성이다."""
    agent = LoggingAgent(db_path)
    bus.subscribe(agent.on_event)  # 이 한 줄을 빼도 나머지는 그대로 동작하고 기록만 쌓이지 않는다
    agent.prune()  # 시작할 때 보관 정책(기본 30일·5만 건)을 한 번 적용한다. Raid 데이터는 건드리지 않는다.
    store = RaidStore(db_path)
    sessions = SessionStore(db_path)
    provider, note = calendar_from_env(os.environ, db_path, LocalCalendar)  # F3023: CALENDAR_PROVIDER=google 이면 Google, 아니면 로컬. Tool 은 그대로다
    set_calendar(provider, store)
    if note:
        bus.publish("calendar.fallback", level="WARN", source="app", message=note)
    # F3021 비교용 스위치: 환경 변수(DAWNBREAK_WORKER_LLM, DAWNBREAK_VERIFIER = 0 이면 끔)나 인자로 정한다. 기본은 둘 다 켬.
    flag = lambda value, env: value if value is not None else os.getenv(env, "1") != "0"
    agent_graph = Agent(llm or llm_from_env(), worker_llm=flag(worker_llm, "DAWNBREAK_WORKER_LLM"), verifier=flag(verifier, "DAWNBREAK_VERIFIER"),
                       explain=explain if explain is not None else os.getenv("DAWNBREAK_EXPLAIN", "0") == "1")
    memory = ConversationStore(db_path=db_path, ttl_hours=int(os.getenv("DAWNBREAK_CONTEXT_TTL_HOURS", "168")))
    runs = RunManager(agent_graph, memory, make_finish(), sleep=sleep, events=agent.run_events)

    app = FastAPI(title="DAWN BREAK — DUSK PROTOCOL")
    app.state.logging_agent, app.state.raid_store, app.state.session_store = agent, store, sessions  # 테스트가 상태를 확인할 수 있게
    app.state.runs, app.state.conversations = runs, memory
    app.add_middleware(SessionMiddleware, store=sessions)
    app.include_router(session.make_router(sessions))
    app.include_router(intel.router)
    app.include_router(raid.router)
    app.include_router(raids.make_router(store))
    app.include_router(calendar.router)
    app.include_router(logs.make_router(agent))
    app.include_router(monitor.make_router(agent))
    app.include_router(chat.make_router(runs, memory, agent_graph))

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
