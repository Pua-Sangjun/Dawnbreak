"""로깅 Agent 의 검증: 한 번의 실행이 남긴 '이벤트'만 읽고 이상 징후를 규칙으로 판정한다 (LLM 을 쓰지 않는다).

- 근거 이벤트(계획 이벤트)가 없으면 '이상 없음'이 아니라 '판정 불가'(not_evaluable)다.
- 결과는 Planner(메인 Agent)가 그대로 참조하는 구조다: {status, findings, counts, reason}
    status: ok | anomaly | not_evaluable
    finding: {rule, severity, tool, count, message}
- 임계값은 Monitor 와 같은 값을 쓴다 (monitor.REPEAT_CALLS, monitor.EXCESSIVE_REPLANS).
"""

import json
from collections import Counter

from ..monitor import EXCESSIVE_REPLANS, REPEAT_CALLS


def inspect_run(events_fn, run_id):
    """이벤트 조회 함수로 한 실행을 검증한다. 조회가 없거나 실패하면 '판정 불가' (검증 때문에 실행이 멈추지 않는다)."""
    if events_fn is None:
        return {"status": "not_evaluable", "reason": "실행 로그를 읽을 수 없어 판정할 수 없습니다", "findings": [], "counts": {}}
    try:
        events = events_fn(run_id)
    except Exception:  # noqa: BLE001 — 로그 조회 실패는 판정 불가일 뿐이다
        return {"status": "not_evaluable", "reason": "실행 로그를 읽지 못해 판정할 수 없습니다", "findings": [], "counts": {}}
    return inspect_events(events)


def inspect_events(events):
    """events: 한 실행의 이벤트 [{event, source, payload}] (발행 순서)."""
    plans = [e for e in events if e["event"] == "agent.plan"]
    if not plans:
        return {"status": "not_evaluable", "reason": "이 실행의 계획 이벤트가 없어 판정할 수 없습니다", "findings": [], "counts": {}}

    planned = {tool for e in plans for tool in (e["payload"].get("tools") or [])}
    calls = Counter()
    for e in events:
        if e["event"] == "tool.call":
            calls[(e["source"], json.dumps((e["payload"].get("args") or {}), sort_keys=True, default=str))] += 1
    replans = sum(1 for e in events if e["event"] == "agent.replan")
    called_tools = {tool for tool, _ in calls}
    guarded = [e for e in events if e["event"] == "agent.guard" and e["payload"].get("kind") == "unplanned_tool"]

    findings = []
    for (tool, _), count in calls.items():
        if count >= REPEAT_CALLS:
            findings.append({"rule": "repeated_tool_call", "severity": "warn", "tool": tool, "count": count,
                             "message": f"{tool}이(가) 같은 입력으로 {count}번 호출되었습니다"})
    if replans >= EXCESSIVE_REPLANS:
        findings.append({"rule": "excessive_replanning", "severity": "warn", "tool": None, "count": replans,
                         "message": f"재계획이 {replans}번 일어났습니다 (기준 {EXCESSIVE_REPLANS}번 이상)"})
    unplanned = sorted((called_tools - planned) | {g["payload"].get("tool") for g in guarded if g["payload"].get("tool")})
    for tool in unplanned:
        findings.append({"rule": "unplanned_tool_call", "severity": "critical", "tool": tool, "count": 1,
                         "message": f"계획에 없던 Tool {tool} 호출이 있었습니다"})
    return {"status": "anomaly" if findings else "ok", "reason": None, "findings": findings,
            "counts": {"tool_calls": sum(calls.values()), "replans": replans, "planned_tools": sorted(planned)}}
