"""Agent 실행 관리: 실행 컨텍스트(한도·취소), 단계 기록기, 백그라운드 실행.

POST /api/chat 은 실행을 시작하고 바로 run_id 를 돌려준다. Agent 는 스레드에서 돌고, 이 모듈의 Run 이 '실제 단계 상태'를 담는다.
프론트는 GET /api/chat/runs/{id} 로 그 상태를 읽는다 — 시간으로 흉내 낸 진행 표시가 아니다.
"""

import contextvars
import copy
import secrets
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

import re

from ..events import bus, current_run
from .analyzer import clean
from .inspector import inspect_run
from .llm import LLMError
from .schemas import ALLOWED_TOOLS, MAX_TOOL_CALLS, RUN_TIMEOUT_S, STEPS

TERMINAL = ("completed", "needs_input", "failed", "cancelled", "timeout")


def first_sentences(text, limit=3):
    """진단은 세 문장 이내여야 한다 (LLM 이 더 길게 써도 앞의 세 문장만 쓴다). 화면은 일반 텍스트라 마크다운 기호(**, `)는 뺀다."""
    text = text.replace("**", "").replace("`", "")
    parts = re.findall(r"[^.!?。]+[.!?。]?", text.strip())
    return " ".join(p.strip() for p in parts[:limit] if p.strip())


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class AgentStop(Exception):
    """실행을 멈추는 신호. code 는 사용자용 오류 코드다."""

    code = "INTERNAL"

    def __init__(self, detail=""):
        super().__init__(detail or self.code)


class RunCancelled(AgentStop):
    code = "CANCELLED"


class RunTimeout(AgentStop):
    code = "TIMEOUT"


class ToolBudgetExceeded(AgentStop):
    code = "TOOL_BUDGET"


class UnplannedTool(AgentStop):
    code = "UNPLANNED_TOOL"


class Run:
    def __init__(self, run_id, owner_id, session_id, message_length):
        self.id, self.owner_id, self.session_id = run_id, owner_id, session_id
        self.status = "queued"
        self.created_at = self.updated_at = _now()
        self.message_length = message_length
        self.steps = [{"name": n, "status": "pending", "attempts": 0, "started_at": None, "ended_at": None, "duration_ms": None, "summary": None} for n in STEPS]
        self.plan = {"tools": [], "replan": 0}
        self.tool_calls, self.replans = [], []
        self.result = self.error = None
        self.inspection = self.diagnosis = None  # 로깅 Agent 의 검증(규칙)과 진단(LLM)은 분리해서 보관한다
        self.timeline = []  # 실제로 일어난 일을 순서대로: step · tool · replan · verify · guard (화면의 재계획 지점 표시 근거)
        self.lock = threading.Lock()

    def snapshot(self):
        with self.lock:
            return copy.deepcopy({"id": self.id, "status": self.status, "created_at": self.created_at, "updated_at": self.updated_at,
                                  "steps": self.steps, "plan": self.plan, "tool_calls": self.tool_calls, "replans": self.replans,
                                  "result": self.result, "error": self.error, "inspection": self.inspection, "diagnosis": self.diagnosis, "timeline": self.timeline})


class Recorder:
    """노드가 실제로 시작·종료할 때 호출한다. Run 상태를 갱신하고 agent.* 이벤트를 발행한다."""

    def __init__(self, run):
        self.run = run
        self._started = {}
        self._t0 = time.perf_counter()
        self._open_step = {}   # 단계 이름 → 타임라인의 진행 중 항목
        self._open_tool = {}   # Tool 이름 → 타임라인의 진행 중 항목
        self.current = None    # 지금(또는 방금까지) 실행 중인 단계

    def _add(self, **entry):
        """타임라인에 '실제로 일어난 일'을 일어난 순서대로 더한다. 호출하는 쪽이 run.lock 을 잡고 있어야 한다."""
        entry["seq"] = len(self.run.timeline)
        entry["at_ms"] = round((time.perf_counter() - self._t0) * 1000)
        self.run.timeline.append(entry)
        return entry

    def _step(self, name):
        return next(s for s in self.run.steps if s["name"] == name)

    def step_start(self, name):
        with self.run.lock:
            step = self._step(name)
            step.update(status="running", attempts=step["attempts"] + 1, started_at=_now(), ended_at=None, duration_ms=None)
            self.run.status, self.run.updated_at = "running", _now()
            attempt = step["attempts"]
            self._open_step[name] = self._add(kind="step", name=name, attempt=attempt, status="running", duration_ms=None, summary=None)
            self.current = name
        self._started[name] = time.perf_counter()
        bus.publish("agent.step.start", source="agent", message=f"{name} 시작", step=name, attempt=attempt)

    def step_end(self, name, ok=True, summary=None, skipped=False):
        ms = round((time.perf_counter() - self._started.pop(name, time.perf_counter())) * 1000)
        with self.run.lock:
            step = self._step(name)
            step.update(status="skipped" if skipped else ("done" if ok else "failed"), ended_at=_now(), duration_ms=ms, summary=summary)
            self.run.updated_at = _now()
            attempt = step["attempts"]
            entry = self._open_step.pop(name, None)
            if entry is not None:
                entry.update(status=step["status"], duration_ms=ms, summary=summary)
        bus.publish("agent.step.end", level="INFO" if ok else "WARN", source="agent", message=f"{name} {'완료' if ok else '실패'}", duration_ms=ms,
                    step=name, ok=ok, attempt=attempt, summary=summary)

    def close_open(self):
        """실행이 끝났는데 아직 열려 있는 단계·Tool 항목(취소·시간 초과로 중단된 것)을 '중단됨'으로 닫는다. 영원히 '진행 중'으로 남지 않게."""
        with self.run.lock:
            for entry in self.run.timeline:
                if entry["kind"] in ("step", "tool") and entry["status"] == "running":
                    entry["status"] = "interrupted"
            for step in self.run.steps:  # 집계 단계도 같이: 중단된 단계가 '진행 중'으로 남지 않게
                if step["status"] == "running":
                    step["status"] = "interrupted"
            self._open_step.clear()
            self._open_tool.clear()

    def skip_pending(self):
        with self.run.lock:
            for step in self.run.steps:
                if step["status"] == "pending":
                    step["status"] = "skipped"

    def analyze(self, info):
        bus.publish("agent.analyze", source="agent", message=f"의도 {info['intent']}", **info)

    def plan(self, tools, replan, tasks=None):
        with self.run.lock:
            self.run.plan = {"tools": list(tools), "replan": replan}
        bus.publish("agent.plan", source="agent", message=f"계획 {len(tools)}개 Tool", tools=list(tools), replan=replan, tasks=tasks or [])

    def replan(self, n, reason, tool, code=None):
        with self.run.lock:
            self.run.replans.append({"n": n, "reason": reason, "tool": tool})
            self._add(kind="replan", n=n, reason=reason, tool=tool, code=code, after=self.current)  # after: 이 재계획을 부른 단계
        bus.publish("agent.replan", level="WARN", source="agent", message=f"재계획 {n}회: {reason}", n=n, reason=reason, tool=tool, code=code)

    def tool_start(self, tool):
        """Tool 호출을 시작할 때. 긴 실행 중에 '지금 무엇을 하는지'를 보여 주는 근거다."""
        with self.run.lock:
            self._open_tool[tool] = self._add(kind="tool", tool=tool, step=self.current, status="running", ok=None, code=None, duration_ms=None, reused=False)
            self.run.updated_at = _now()

    def tool(self, tool, result, ms, reused=False):
        code = None if result["ok"] else result["error"]["code"]
        with self.run.lock:
            self.run.tool_calls.append({"tool": tool, "ok": result["ok"], "code": code, "duration_ms": ms, "reused": reused})
            entry = None if reused else self._open_tool.pop(tool, None)
            if entry is None:
                entry = self._add(kind="tool", tool=tool, step=self.current)
            entry.update(status="reused" if reused else ("ok" if result["ok"] else "failed"), ok=result["ok"], code=code, duration_ms=ms, reused=reused)
            self.run.updated_at = _now()
        if reused:
            bus.publish("agent.reuse", source="agent", message=f"{tool} 결과 재사용", tool=tool)

    def constraint(self, info):
        """JUDGE 가 제약 불충족을 확인한 순간 (F3009). 재계획의 원인이 Tool 실패가 아니라 제약이라는 것을 타임라인에 남긴다."""
        with self.run.lock:
            self._add(kind="constraint", code="CONSTRAINT_UNSATISFIED", verdict=info["verdict"], shortfall_min=info["shortfall_min"])
        bus.publish("agent.constraint", level="WARN", source="agent", message="제약 불충족: 일출 전에 끝나지 않음", code="CONSTRAINT_UNSATISFIED",
                    verdict=info["verdict"], shortfall_min=info["shortfall_min"])

    def alternatives(self, record):
        """대안 탐색과 재검증의 결과. 후보·탐색한 변수·채택 여부만 남기고 사용자 문장은 남기지 않는다."""
        items = record.get("items", [])
        searched = [{"kind": d["kind"], "explored": d["explored"], "reason": d.get("reason")} for d in record.get("dimensions", [])]
        verdicts = [i["judgement"]["verdict"] for i in items]
        with self.run.lock:
            self._add(kind="alternatives", count=len(items), kinds=[i["kind"] for i in items], verdicts=verdicts, searched=searched, blocked=record.get("blocked"))
        bus.publish("agent.alternatives", source="agent", message=f"대안 {len(items)}개 제시", count=len(items), kinds=[i["kind"] for i in items], verdicts=verdicts,
                    searched=searched, dropped=record.get("dropped", []), adopted=[], blocked=record.get("blocked"))

    def message(self, sender, receiver, kind, body):
        """Agent 사이에 오간 메시지 (작업 목록·수행 결과·검증·계획 변경 요청). 인자 값은 남기지 않고 구조만 남긴다."""
        bus.publish("agent.msg", source="agent", message=f"{sender} → {receiver}: {kind}", sender=sender, receiver=receiver, kind=kind, **body)

    def worker_decision(self, task, action, accepted, reason, changed=None):
        bus.publish("agent.worker.decision", level="INFO" if accepted else "WARN", source="agent", message=f"worker {action}: {'반영' if accepted else '반영하지 않음'}",
                    task=task["id"], tool=task["tool"], action=action, accepted=accepted, reason=reason, changed=changed or [])

    def verify(self, inspection):
        with self.run.lock:
            self._add(kind="verify", status=inspection["status"], rules=[f["rule"] for f in inspection["findings"]])
        bus.publish("agent.verify", level="WARN" if inspection["status"] == "anomaly" else "INFO", source="agent",
                    message=f"검증: {inspection['status']}", status=inspection["status"], rules=[f["rule"] for f in inspection["findings"]], reason=inspection.get("reason"))

    def guard(self, kind, tool=None):
        with self.run.lock:
            self._add(kind="guard", guard=kind, tool=tool, step=self.current)
        bus.publish("agent.guard", level="WARN", source="agent", message=f"차단: {kind}", kind=kind, tool=tool)


@dataclass
class RunContext:
    run_id: str
    recorder: Recorder
    cancel: threading.Event
    deadline: float
    sleep: object
    tool_budget: int = MAX_TOOL_CALLS
    tool_calls: int = 0
    allowed: set = field(default_factory=lambda: set(ALLOWED_TOOLS))
    events: object = None  # 이 실행의 이벤트를 읽는 함수 (로깅 Agent 의 검증 근거). 없거나 실패하면 '판정 불가'
    worker_llm: bool = True
    cache: dict = field(default_factory=dict)
    attempts: Counter = field(default_factory=Counter)
    lock: object = field(default_factory=threading.Lock)  # 병렬로 도는 작업 묶음이 호출 횟수·예산을 함께 세므로
    worker_used: Counter = field(default_factory=Counter)  # 작업 종류별 Worker LLM 재시도 횟수 (재계획을 넘어 실행 단위로 누적)
    worker_tried: dict = field(default_factory=dict)  # 작업 종류별로 이미 시도한 검색어 (Worker 가 같은 곳을 맴돌지 않게)

    def check(self):
        if self.cancel.is_set():
            raise RunCancelled()
        if time.monotonic() > self.deadline:
            raise RunTimeout()

    def pause(self, seconds):
        self.sleep(seconds)
        self.check()


class RunBusy(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code  # RUN_IN_PROGRESS | BUSY


class RunManager:
    def __init__(self, runner, memory, finish, sleep=None, max_concurrent=4, keep=50, timeout=RUN_TIMEOUT_S, events=None):
        """finish(kind_state, run) 로 결과를 만들고 저장하는 일은 호출자(chat API 조립부)가 넘겨 준다."""
        self.runner, self.memory, self.finish = runner, memory, finish
        self.sleep = sleep
        self.events = events  # run_id → 그 실행의 이벤트 (로깅 Agent 의 검증·진단 근거). 없으면 '판정 불가'
        self.max_concurrent, self.keep, self.timeout = max_concurrent, keep, timeout
        self._runs, self._active = {}, {}
        self._cancels = {}
        self._lock = threading.Lock()

    def start(self, owner_id, session_id, message):
        with self._lock:
            self._prune()
            key = (owner_id, session_id)
            if key in self._active:
                raise RunBusy("RUN_IN_PROGRESS")  # 같은 세션에서 이미 실행 중 (중복 요청)
            if len(self._active) >= self.max_concurrent:
                raise RunBusy("BUSY")
            run = Run(f"run-{secrets.token_hex(5)}", owner_id, session_id, len(message))
            cancel = threading.Event()
            self._runs[run.id], self._active[key], self._cancels[run.id] = run, run.id, cancel
        # 요청의 컨텍스트(세션·소유자·요청 id)를 스레드로 가져간다 — 실행 중 이벤트가 같은 세션·소유자로 기록된다
        context = contextvars.copy_context()
        threading.Thread(target=context.run, args=(self._execute, run, message, cancel), daemon=True, name=run.id).start()
        return run

    def _execute(self, run, message, cancel):
        token = current_run.set(run.id)
        started = time.perf_counter()
        recorder = Recorder(run)
        sleep = self.sleep or (lambda seconds: cancel.wait(seconds))
        ctx = RunContext(run.id, recorder, cancel, time.monotonic() + self.timeout, sleep, events=self.events)
        memory = self.memory.get(run.owner_id, run.session_id)
        state, stop = None, None
        bus.publish("agent.run.start", source="agent", message="실행 시작", message_length=run.message_length)
        try:
            state = self.runner.run(message, memory, ctx)
        except AgentStop as exc:
            stop = exc
        except Exception as exc:  # noqa: BLE001 — 내부 예외 문구는 사용자·응답에 올리지 않고 유형만 기록한다
            stop = AgentStop(type(exc).__name__)
            bus.publish("agent.error", level="ERROR", source="agent", message="예기치 못한 오류", error_type=type(exc).__name__)
        try:
            status, result, error = self.finish(state, stop, run, memory, message, self.memory)
        except Exception as exc:  # noqa: BLE001 — 결과 정리가 실패해도 실행은 안전하게 끝낸다
            bus.publish("agent.error", level="ERROR", source="agent", message="결과 정리 실패", error_type=type(exc).__name__)
            status, result, error = "failed", None, {"code": "INTERNAL", "message": "응답을 만들지 못했습니다. 잠시 후 다시 시도해 주세요."}
        recorder.skip_pending()
        recorder.close_open()
        self._inspect_and_diagnose(run, recorder, status, error)
        calls = [c for c in run.tool_calls if not c["reused"]]
        bus.publish("agent.run.end", level="INFO" if status in ("completed", "needs_input") else "WARN", source="agent",
                    message=f"실행 종료: {status}", duration_ms=round((time.perf_counter() - started) * 1000), status=status,
                    replans=len(run.replans), tool_calls=len(calls), error_code=(error or {}).get("code"),
                    answer_source=(result or {}).get("source"))
        # 종료 이벤트를 먼저 발행한다: 클라이언트가 '끝남'을 본 시점에는 이 실행의 이벤트가 모두 기록되어 있다
        with run.lock:
            run.status, run.result, run.error, run.updated_at = status, result, error, _now()
        with self._lock:
            self._active.pop((run.owner_id, run.session_id), None)
            self._cancels.pop(run.id, None)
        current_run.reset(token)

    def _inspect_and_diagnose(self, run, recorder, status, error):
        """로깅 Agent: 실행이 끝난 뒤 로그로 규칙 판정을 하고, '이상'일 때만 LLM 으로 원인을 진단한다 (진단은 판정과 구분해 저장).

        정상·판정 불가 실행에는 LLM 을 부르지 않는다. 진단이 실패해도 판정과 실행 로그는 그대로 남는다.
        """
        inspection = inspect_run(self.events, run.id)
        with run.lock:
            run.inspection = inspection
        recorder.verify({**inspection, "reason": inspection.get("reason") or "final"})
        if inspection["status"] != "anomaly":
            return
        with run.lock:
            summary = {"result": status, "error_code": (error or {}).get("code"),
                       "findings": [{k: f[k] for k in ("rule", "tool", "count")} for f in inspection["findings"]],
                       "tool_calls": [{"tool": c["tool"], "code": c["code"], "reused": c["reused"]} for c in run.tool_calls][:20],
                       "replans": [{"reason": r["reason"], "tool": r["tool"]} for r in run.replans]}
        try:
            diagnosis = {"status": "ok", "text": first_sentences(clean(self.runner.llm.diagnose(summary), 600), 3)}
        except LLMError as exc:
            diagnosis = {"status": "failed", "error_code": exc.code}
        except Exception:  # noqa: BLE001 — 진단 실패가 실행 결과를 바꾸지 않는다
            diagnosis = {"status": "failed", "error_code": "INTERNAL"}
        with run.lock:
            run.diagnosis = diagnosis
        bus.publish("agent.diagnosis", level="INFO" if diagnosis["status"] == "ok" else "WARN", source="agent",
                    message=f"진단 {diagnosis['status']}", status=diagnosis["status"], rules=[f["rule"] for f in inspection["findings"]],
                    text=diagnosis.get("text"), error_code=diagnosis.get("error_code"))

    def get(self, run_id, owner_id):
        run = self._runs.get(run_id)
        return run.snapshot() if run and run.owner_id == owner_id else None  # 남의 실행은 '없는 것'으로 보인다

    def cancel(self, run_id, owner_id):
        run = self._runs.get(run_id)
        if not run or run.owner_id != owner_id:
            return None
        cancel = self._cancels.get(run_id)
        if cancel is None:
            return False  # 이미 끝났다
        cancel.set()
        return True

    def active(self, owner_id, session_id):
        return self._active.get((owner_id, session_id))

    def _prune(self):
        finished = [r for r in self._runs.values() if r.status in TERMINAL]
        finished.sort(key=lambda r: r.updated_at)
        for run in finished[: max(0, len(finished) - self.keep)]:
            self._runs.pop(run.id, None)
