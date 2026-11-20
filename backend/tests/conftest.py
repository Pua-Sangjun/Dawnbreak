import json
import os
import sys
from pathlib import Path

# app 을 import 하기 전에 정해야 한다. 테스트가 실제 data/dawnbreak.db 를 건드리지 않게 한다.
os.environ["DAWNBREAK_DB"] = ":memory:"
# GMS 키는 backend/.env 에 있지만 기본 테스트는 실제 LLM 을 부르지 않는다. 빈 값을 미리 넣어 두면 dotenv 가 덮어쓰지 않는다.
# 실제 GMS 테스트는 tests/live 에 따로 있고 DAWNBREAK_LIVE=1 일 때만 돈다.
os.environ["GMS_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from app import http_client  # noqa: E402
from app.events import bus  # noqa: E402
from app.tools import PHOTON, SUNRISE, METEO, TVMAZE  # noqa: E402

# 실제 API 를 호출해 녹화한 응답. 손으로 만든 값이 아니다 (tests/fixtures/recorded.json).
RECORDED = json.loads((Path(__file__).parent / "fixtures" / "recorded.json").read_text())


class FakeHttp:
    """등록한 (조건, 응답) 중 처음 맞는 것을 돌려준다. 등록하지 않은 호출은 네트워크 실패(599)로 본다."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get_json(self, url, params=None):
        params = params or {}
        self.calls.append((url, params))
        for match, payload in self.routes:
            if match(url, params):
                return payload
        return {"_status": 599}


def photon(query, key):
    return (lambda u, p: u == PHOTON and p.get("q") == query), RECORDED[key]


def sunrise(date_start, key):
    return (lambda u, p: u == SUNRISE and p.get("date_start") == date_start), RECORDED[key]


def meteo(payload):
    return (lambda u, p: u == METEO), payload


def tvmaze(path, payload):
    return (lambda u, p: u == f"{TVMAZE}{path}"), payload


@pytest.fixture
def fake_http():
    def install(*routes):
        fake = FakeHttp(list(routes))
        http_client.set_http(fake)
        return fake

    yield install
    http_client.set_http(http_client.LiveHttp())


def sign_in(client):
    """브라우저가 처음 접속할 때처럼 서버에서 소유자 토큰과 세션을 발급받아 기본 헤더로 붙인다."""
    issued = client.post("/api/session").json()
    client.headers.update({"X-Owner-Token": issued["owner_token"], "X-Session-Id": issued["session_id"]})
    return issued


def new_session(client):
    """같은 소유자의 새 세션(다른 탭)을 서버에서 발급받아 그 헤더를 돌려준다."""
    return {"X-Session-Id": client.post("/api/session", headers={"X-Session-Id": ""}).json()["session_id"]}


@pytest.fixture
def client():
    """테스트마다 새 메모리 DB 로 앱을 만든다. 실행 DB(data/dawnbreak.db)는 건드리지 않는다."""
    from fastapi.testclient import TestClient
    from app.main import create_app

    bus._subscribers.clear()
    c = TestClient(create_app(":memory:"))
    sign_in(c)
    yield c
    bus._subscribers.clear()


@pytest.fixture
def events():
    """발행된 이벤트를 모은다."""
    seen = []
    bus._subscribers.clear()
    bus.subscribe(seen.append)
    yield seen
    bus._subscribers.clear()


# ---- Agent: 가짜 LLM ----

class FakeLLM:
    """analyze 는 준비한 결과(dict) 또는 예외를 순서대로 돌려주고, 마지막 항목은 계속 쓴다. explain 은 문자열 또는 예외."""

    def __init__(self, analyses=(), explain=None, gate=None, worker=(), diagnosis="Worker 가 같은 Tool 을 반복 호출했습니다."):
        self.analyses, self.explain_text, self.gate = list(analyses), explain, gate
        self.worker_script, self.diagnosis = list(worker), diagnosis
        self.analyze_calls, self.explain_calls, self.worker_calls, self.diagnose_calls = [], [], [], []
        self.contexts = []  # ANALYZE 가 받은 context (이전 확정 조건 포함)

    def analyze(self, message, context):
        self.analyze_calls.append(message)
        self.contexts.append(context)
        if self.gate is not None:
            self.gate.wait(5)
        item = self.analyses.pop(0) if len(self.analyses) > 1 else self.analyses[0]
        if isinstance(item, Exception):
            raise item
        return item

    def worker_decide(self, view):
        """준비한 결정을 순서대로(마지막은 반복) 돌려준다. 없으면 '계획 변경'을 요청한다."""
        self.worker_calls.append(view)
        if not self.worker_script:
            return {"action": "replan", "query": None, "reason": "고칠 방법을 모름"}
        item = self.worker_script.pop(0) if len(self.worker_script) > 1 else self.worker_script[0]
        if isinstance(item, Exception):
            raise item
        return item

    def diagnose(self, summary):
        self.diagnose_calls.append(summary)
        if isinstance(self.diagnosis, Exception):
            raise self.diagnosis
        return self.diagnosis

    def explain(self, facts):
        from app.agent.llm import LLMError

        self.explain_calls.append(facts)
        if self.explain_text is None:
            raise LLMError("FAILED")
        if isinstance(self.explain_text, Exception):
            raise self.explain_text
        return self.explain_text


def analysis(intent="plan_raid", **quotes):
    """quotes: 슬롯=(값, 메시지에서 인용한 구절). evidence 를 자동으로 채운다. 값만 주려면 인용 없는 슬롯으로 둔다."""
    raw = {"intent": intent, "show_query": None, "season": None, "episodes": None, "place_query": None, "date": None, "start": None,
           "evidence": [], "ambiguities": [], "intent_reason": "테스트용 분류"}
    for slot, (value, quote) in quotes.items():
        raw[slot] = value
        if quote is not None:
            raw["evidence"].append({"slot": slot, "quote": quote})
    return raw


@pytest.fixture
def agent_client():
    """FakeLLM 을 넣은 앱을 만들어 로그인한 TestClient 를 돌려주는 팩토리. 대기(sleep)는 하지 않는다."""
    from fastapi.testclient import TestClient
    from app.main import create_app

    from app.logging_agent import LoggingAgent

    def make(llm, db_path=":memory:", **kwargs):
        # 앞선 앱의 LoggingAgent 만 치운다 (events 같은 테스트용 구독자는 남긴다)
        bus._subscribers[:] = [s for s in bus._subscribers if not isinstance(getattr(s, "__self__", None), LoggingAgent)]
        c = TestClient(create_app(db_path, llm=llm, sleep=lambda s: None, **kwargs))
        sign_in(c)
        return c

    yield make
    bus._subscribers.clear()
