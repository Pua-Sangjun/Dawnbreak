"""LangGraph 상태 기계: ANALYZE → PLAN → EXECUTE → JUDGE → RESPOND (+ 실패 시 REPLAN).

LangGraph 는 '순서와 분기'만 맡는다. LLM 은 ANALYZE(조건 추출)와 RESPOND(선택적 설명)에서만 쓰이고,
PLAN·EXECUTE·JUDGE 는 규칙 기반이다. 판정 계산은 기존 judge.py 한 곳이다.

재계획 의미: 최초 계획은 세지 않는다. 복구 가능한 실패(UPSTREAM, 다른 검색어로 재시도 가능한 NO_RESULT)가 날 때마다 REPLAN 이
실행되며 replan 카운터가 1 늘어난다. 카운터가 MAX_REPLANS(3)에 이미 도달한 상태에서 또 실패하면 4번째 재계획을 하지 않고 REPLAN_LIMIT 로 끝낸다.
→ 계획은 최대 4번(최초 1 + 재계획 3), 같은 Tool 은 최대 4번 호출된다.
"""

from typing import TypedDict

from langgraph.graph import END, StateGraph

from ..clock import today
from ..events import bus
from . import alternatives, analyzer, executor, inspector, planner, responder, worker
from .llm import LLMError
from .schemas import MAX_MESSAGE_LEN, MAX_REPLANS


class AgentState(TypedDict, total=False):
    message: str
    analysis: dict
    conditions: dict
    resolved: dict
    plan: list
    variant_index: dict
    replan_count: int
    failure: dict
    clarification: dict
    judgement: dict
    judgement_hash: str
    error: dict
    result: dict
    status: str
    task_results: list
    unresolved: dict
    anomaly: dict
    inspection: dict
    schedule: dict
    constraint: dict
    alt_mode: bool
    alt_done: bool
    alt_blocked: bool
    alternatives: dict
    verify_acted: list
    unplanned_seen: list


def _ctx(config):
    return config["configurable"]["ctx"]


def invalidate(previous, current, resolved):
    """조건이 바뀌면 그 조건에서 파생된 확정 결과를 버린다 (오래된 결과로 판정하지 않기 위해)."""
    resolved = dict(resolved)

    def changed(key):  # 이름은 공백·대소문자 차이를 무시하고 비교한다
        return analyzer.norm(previous.get(key, "")) != analyzer.norm(current.get(key, ""))

    drops = []
    if changed("show_query"):
        drops += ["show", "seasons", "episodes", "selected", "missing_episodes", "weather"]
    if previous.get("season") != current.get("season") or previous.get("episodes") != current.get("episodes"):
        drops += ["episodes", "selected", "missing_episodes"]
    if changed("place_query"):
        drops += ["place", "weather"]
    if previous.get("date") != current.get("date") or previous.get("start") != current.get("start"):
        drops += ["weather"]
    for key in drops:
        resolved.pop(key, None)
    return resolved


def alternatives_judge(ctx, state):
    """JUDGE #2: 제약 불충족 재계획 뒤의 대안 후보 생성과 재검증. 원안 판정(state['judgement'])은 건드리지 않는다."""
    try:
        record = alternatives.search(ctx, state, state["judgement"], lambda alt: executor.run_judge(ctx, alt),
                                     lambda alt: executor.rejudge_same_dawn(ctx, alt, state["judgement"]))
    except Exception as exc:  # noqa: BLE001 — 대안 탐색이 실패해도 원안의 답변은 그대로 나간다
        bus.publish("agent.error", level="ERROR", source="agent", message="대안 탐색 실패", error_type=type(exc).__name__)
        record = {"explored": False, "items": [], "dimensions": [], "blocked": "error"}
    ctx.recorder.alternatives(record)
    ctx.recorder.step_end("judge", ok=True, summary=f"대안 검증 · {len(record['items'])}개 제시")
    resolved = {**state["resolved"], "last_alternatives": [{"id": i["id"], "kind": i["kind"], "changes": i["changes"]} for i in record["items"]]}
    return {"alt_mode": False, "alt_done": True, "alternatives": record, "resolved": resolved}


def build_graph(llm, verifier=True, explain=False):
    def analyze_node(state, config):
        ctx = _ctx(config)
        rec = ctx.recorder
        rec.step_start("analyze")
        try:
            raw = llm.analyze(state["message"], {"today": today(), "previous": analyzer.context_view(state.get("conditions"))})  # 후속 질문을 이전 조건과 함께 해석한다
        except LLMError as exc:
            rec.step_end("analyze", ok=False, summary=f"LLM {exc.code}")
            return {"error": {"code": exc.code, "message": responder.error_text(exc.code)}}
        checked = analyzer.validate_analysis(raw, state["message"], today())
        previous = state.get("conditions", {})
        conditions = analyzer.merge_conditions(previous, checked["slots"])
        resolved = invalidate(previous, conditions, state.get("resolved", {}))
        missing = analyzer.missing_required(checked["intent"], conditions)
        reason = analyzer.clean(raw.get("intent_reason") or "", 120) if isinstance(raw, dict) else ""
        rec.analyze({"intent": checked["intent"], "slots": sorted(checked["slots"]), "dropped": checked["dropped"], "corrected": checked["corrected"],
                     "missing": missing, "reason": reason or None, "with_context": bool(analyzer.context_view(previous))})  # LLM 이 실행 흐름을 정하는 판단(의도)과 그 이유
        update = {"analysis": checked, "conditions": conditions, "resolved": resolved}
        ambiguous_start = checked["intent"] in analyzer.ACTIONABLE and any(d["slot"] == "start" and d["reason"] == "ambiguous_12h" for d in checked["dropped"])
        if missing:
            question = responder.missing_text(missing)
            update.update(executor.clarify("missing", question, missing=missing))
        elif ambiguous_start:
            update.update(executor.clarify("ambiguous", responder.AMBIGUOUS_START, missing=["start"]))
        rec.step_end("analyze", summary=f"{checked['intent']}" + (f" · 부족 {len(missing)}" if missing else ""))
        return update

    def plan_node(state, config):
        rec = _ctx(config).recorder
        rec.step_start("plan")
        alt = bool(state.get("alt_mode"))
        steps = planner.make_alt_tasks(state) if alt else planner.make_tasks(state)  # 제약 불충족 재계획이면 대안 탐색 계획을 세운다
        rec.plan([s["tool"] for s in steps], state.get("replan_count", 0), planner.task_summary(steps))
        rec.step_end("plan", summary="대안 탐색·재판정" if alt else f"Tool {len(steps)}개")
        return {"plan": steps}

    def execute_node(state, config):
        ctx = _ctx(config)
        ctx.recorder.step_start("execute")
        ctx.allowed = {s["tool"] for s in state["plan"]}  # 계획에 없는 Tool 은 호출 관문에서 막힌다
        updates = worker.run_tasks(ctx, state, llm, ctx.worker_llm)
        unresolved = updates.pop("unresolved", None)
        if unresolved:  # Worker 가 스스로 풀지 못한 실패는 사유와 함께 Planner 에게 간다
            updates.update(planner.receive(unresolved, state))
        anomaly = updates.pop("anomaly", None)
        if anomaly:  # 계획에 없던 Tool 호출을 Worker 가 막았다 → 처음에는 Planner 가 목록을 다시 구성하고, 같은 Tool 이 또 나오면 멈춘다
            seen = state.get("unplanned_seen", [])
            if anomaly["tool"] in seen:
                updates["error"] = {"code": "UNPLANNED_TOOL", "message": responder.error_text("UNPLANNED_TOOL")}
            else:
                updates["failure"] = {"kind": "verify", "tool": anomaly["tool"], "code": "UNPLANNED_TOOL", "rule": "unplanned_tool_call"}
                updates["unplanned_seen"] = seen + [anomaly["tool"]]
        failure = updates.get("failure")
        ctx.recorder.step_end("execute", ok=not failure and "error" not in updates,
                              summary=(f"{failure['tool']} {failure['code']}" if failure else f"Tool {len([s for s in state['plan'] if s.get('via') != 'judge'])}개"))
        return updates

    def verify_node(state, config):
        """로깅 Agent: 지금까지의 실행 로그를 규칙으로 검증한다. 이상이면 Planner 가 작업 목록을 다시 구성한다 (이상 종류마다 한 번, 재계획 상한 안에서)."""
        ctx = _ctx(config)
        inspection = inspector.inspect_run(ctx.events, ctx.run_id)
        ctx.recorder.verify(inspection)
        ctx.recorder.message("logger", "planner", "verification", {"status": inspection["status"], "rules": [f["rule"] for f in inspection["findings"]]})
        update = {"inspection": inspection}
        acted = state.get("verify_acted", [])
        fresh = [f for f in inspection["findings"] if f["rule"] not in acted]
        if inspection["status"] == "anomaly" and fresh and state.get("replan_count", 0) < MAX_REPLANS:
            update["verify_acted"] = acted + [f["rule"] for f in fresh]
            # Planner 가 작업 목록을 다시 구성해 본다. 구성한 목록이 지금 남은 작업과 같으면 다시 계획해도 달라지는 것이 없으므로
            # 재계획(카운터 소모·같은 단계 반복)을 하지 않고 '동일'이라고만 알린다 → 같은 계획을 반복 생성하지 않는다.
            rebuilt = [t["tool"] for t in planner.make_tasks({**state, **update})]
            pending = [t["tool"] for t in state["plan"] if t.get("via") == "judge"]
            changed = rebuilt != pending
            ctx.recorder.message("planner", "logger", "rebuild", {"changed": changed, "tools": rebuilt})
            if changed:
                update["failure"] = {"kind": "verify", "tool": fresh[0]["tool"] or "-", "code": "VERIFY_" + fresh[0]["rule"].upper(), "rule": fresh[0]["rule"]}
        return update

    def judge_node(state, config):
        ctx = _ctx(config)
        ctx.recorder.step_start("judge")
        ctx.allowed = {"get_dawn", "get_free_busy"}
        if state.get("alt_mode"):
            return alternatives_judge(ctx, state)
        updates = executor.run_judge(ctx, state)
        if "judgement" in updates and any(t.get("kind") == "schedule" for t in state["plan"]):
            updates["schedule"] = executor.check_schedule(ctx, {**state, **updates})
        constraint = None
        if "judgement" in updates and alternatives.eligible(state, updates["judgement"]):
            # 판정은 제대로 끝났지만 제약(일출 전 종료)을 만족하지 못한다 → Tool 실패와 구분되는 원인으로 재계획한다
            constraint = alternatives.constraint_info(updates["judgement"])
            ctx.recorder.constraint(constraint)
            updates["constraint"] = constraint
            updates["failure"] = {"kind": "constraint", "tool": "-", "code": "CONSTRAINT_UNSATISFIED", "rule": "constraint_unsatisfied"}
        failure = updates.get("failure")
        tool_failure = bool(failure) and failure.get("kind") != "constraint"
        if constraint:
            summary = f"CONSTRAINT_UNSATISFIED · 일출을 {constraint['shortfall_min']}분 넘김"
        else:
            summary = f"get_dawn {failure['code']}" if failure else (updates.get("judgement") or {}).get("verdict") or "역산만"
        ctx.recorder.step_end("judge", ok=not tool_failure and "error" not in updates, summary=summary)
        return updates

    def replan_node(state, config):
        ctx = _ctx(config)
        failure = state["failure"]
        count = state.get("replan_count", 0)
        if failure["kind"] == "constraint":
            if count >= MAX_REPLANS:  # 상한: 대안을 탐색하지 않고 원안 판정만 전한다 (실패로 끝내지는 않는다)
                ctx.recorder.guard("replan_limit", None)
                return {"failure": None, "alt_blocked": True, "alternatives": {"explored": False, "items": [], "dimensions": [], "blocked": "replan_limit"}}
            count += 1
            ctx.recorder.replan(count, "constraint_unsatisfied", "-", "CONSTRAINT_UNSATISFIED")
            return {"replan_count": count, "failure": None, "alt_mode": True}
        if count >= MAX_REPLANS:
            ctx.recorder.guard("replan_limit", failure["tool"])
            return {"failure": None, "error": {"code": "REPLAN_LIMIT", "message": responder.error_text("REPLAN_LIMIT")}}
        count += 1
        variants = dict(state.get("variant_index") or {})
        if failure["code"] == "NO_RESULT" and failure["kind"] in ("show", "place"):
            variants[failure["kind"]] = variants.get(failure["kind"], 0) + 1  # 다음 검색어 변형으로
        if failure["kind"] == "verify":
            reason = "verify_" + failure["rule"]
        else:
            reason = "no_result_next_query" if failure["code"] == "NO_RESULT" else "upstream_error"
        ctx.recorder.replan(count, reason, failure["tool"], failure.get("code"))
        if failure["code"] == "UPSTREAM":
            ctx.pause(0.4 * count)  # 외부 서버가 잠깐 불안정할 수 있어 조금 늘려 가며 기다린다
        return {"replan_count": count, "variant_index": variants, "failure": None}

    def respond_node(state, config):
        ctx = _ctx(config)
        rec = ctx.recorder
        rec.step_start("respond")
        result = build_result(state, llm if explain else None)
        rec.step_end("respond", ok="error" not in state, summary=result.get("source"))
        return {"result": result}

    def after_analyze(state):
        if state.get("error") or state.get("clarification"):
            return "respond"
        return "plan" if state["analysis"]["intent"] in ("plan_raid", "ask_info") else "respond"

    def after_execute(state):
        if state.get("failure"):
            return "replan"
        if state.get("error") or state.get("clarification"):
            return "respond"
        if verifier:
            return "verify"
        return "judge" if state["analysis"]["intent"] == "plan_raid" else "respond"

    def after_verify(state):
        if state.get("failure"):
            return "replan"
        return "judge" if state["analysis"]["intent"] == "plan_raid" else "respond"

    def after_judge(state):
        return "replan" if state.get("failure") else "respond"

    def after_replan(state):
        return "respond" if state.get("error") or state.get("alt_blocked") else "plan"

    def after_plan(state):
        return "judge" if state.get("alt_mode") else "execute"  # 대안 탐색은 Tool 실행 없이 바로 판정 엔진으로

    g = StateGraph(AgentState)
    for name, node in (("analyze", analyze_node), ("plan", plan_node), ("execute", execute_node), ("verify", verify_node), ("judge", judge_node), ("replan", replan_node), ("respond", respond_node)):
        g.add_node(name, node)
    g.set_entry_point("analyze")
    g.add_conditional_edges("analyze", after_analyze, {"plan": "plan", "respond": "respond"})
    g.add_conditional_edges("plan", after_plan, {"execute": "execute", "judge": "judge"})
    g.add_conditional_edges("execute", after_execute, {"replan": "replan", "verify": "verify", "judge": "judge", "respond": "respond"})
    g.add_conditional_edges("verify", after_verify, {"replan": "replan", "judge": "judge", "respond": "respond"})
    g.add_conditional_edges("judge", after_judge, {"replan": "replan", "respond": "respond"})
    g.add_conditional_edges("replan", after_replan, {"plan": "plan", "respond": "respond"})
    g.add_edge("respond", END)
    return g.compile()


def build_result(state, llm):
    """RESPOND. 판정이 있으면 LLM 이든 템플릿이든 그 판정을 그대로 전달한다 (해시로 불변 확인)."""
    if state.get("error"):
        return {"kind": "error", "text": state["error"]["message"], "source": "template", "card": None}
    if state.get("clarification"):
        c = state["clarification"]
        return {"kind": "clarify", "text": c["question"], "source": "template", "card": {"type": "clarify", "options": c["options"], "missing": c["missing"]}}
    intent = state["analysis"]["intent"]
    if intent == "smalltalk":
        return {"kind": "info", "text": responder.HELP, "source": "template", "card": None}
    if intent == "unsupported":
        return {"kind": "info", "text": responder.SCOPE, "source": "template", "card": None}
    if intent == "ask_info":
        return {"kind": "info", "text": responder.show_info_text(state), "source": "template", "card": None}
    if not executor.judgement_intact(state):  # 방어: 판정이 비었거나 중간에 바뀌었다면 답변하지 않는다
        return {"kind": "error", "text": responder.GENERIC_ERROR, "source": "template", "card": None}
    facts = responder.raid_facts(state)
    text = responder.raid_text(facts)
    notes = responder.extras(facts, state)
    extra = responder.explanation(llm, facts) if llm is not None else None  # 보조 설명은 기본으로 끈다 (숫자는 검증되지만 의미가 어긋난 조언이 나온 적이 있다)
    body = "\n".join([text, *responder.alternative_lines(state), *notes] + ([extra] if extra else []))
    return {"kind": "verdict", "text": body, "source": "llm" if extra else "template", "card": responder.card(state, facts)}


class Agent:
    """worker_llm: Worker 의 LLM 판단 사용 여부 (F3021 비교용 스위치). verifier: 로깅 Agent 검증 노드 사용 여부."""

    def __init__(self, llm, worker_llm=True, verifier=True, explain=False):
        self.llm, self.worker_llm, self.verifier, self.explain = llm, worker_llm, verifier, explain
        self.graph = build_graph(llm, verifier, explain)

    def run(self, message, memory, ctx):
        ctx.worker_llm = self.worker_llm
        state = {"message": message, "conditions": memory["conditions"], "resolved": memory["resolved"], "replan_count": 0, "variant_index": {"show": 0, "place": 0},
                 "verify_acted": [], "unplanned_seen": []}
        return self.graph.invoke(state, config={"configurable": {"ctx": ctx}, "recursion_limit": 40})

    def mermaid(self):
        return self.graph.get_graph().draw_mermaid()


def make_finish():
    """RunManager 가 실행을 끝낸 뒤 호출한다. (상태, 중단 신호) → (status, result, error) 를 정하고 대화 기록을 저장한다."""

    def finish(state, stop, run, memory, message, store):
        if stop is not None:
            code = stop.code
            text = responder.error_text(code)
            status = {"CANCELLED": "cancelled", "TIMEOUT": "timeout"}.get(code, "failed")
            result, error = None, {"code": code, "message": text}
            conditions, resolved = memory["conditions"], memory["resolved"]  # 실패한 실행은 확정 조건을 바꾸지 않는다
            kind = "error"
            assistant = {"role": "assistant", "text": text, "kind": kind, "card": None, "run_id": run.id}
        else:
            result = state["result"]
            error = state.get("error")
            status = "failed" if error else ("needs_input" if state.get("clarification") else "completed")
            conditions, resolved = (memory["conditions"], memory["resolved"]) if error else (state["conditions"], state["resolved"])
            assistant = {"role": "assistant", "text": result["text"], "kind": result["kind"], "card": result["card"], "run_id": run.id}
            if error:
                result, error = None, {"code": error["code"], "message": error["message"]}
        store.save(run.owner_id, run.session_id, conditions, resolved, [{"role": "user", "text": message[:MAX_MESSAGE_LEN], "kind": "user", "card": None, "run_id": run.id}, assistant])
        return status, result, error

    return finish
