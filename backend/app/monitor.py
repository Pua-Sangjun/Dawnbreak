"""System Monitor 집계. 입력은 api.request 이벤트(실제로 나간 외부 호출) 행뿐이고, 추정값은 만들지 않는다.

- 서버 캐시 적중은 이벤트가 없으므로 요청 수에 들어가지 않는다 ("실제 외부 호출 수").
- 표본이 MIN_SAMPLES 보다 적은 API 는 상태를 단정하지 않고 '데이터 부족'(insufficient)으로 둔다.
- F3020: 판정할 근거 이벤트가 없는 규칙은 '이상 없음'이 아니라 '판정 불가'로 돌려준다.
"""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from math import ceil

MIN_SAMPLES = 5                  # 이보다 적으면 상태 판정 안 함
SLOW_P95_MS = 3000               # p95 가 이 이상이면 느림
DEGRADED_UNAVAILABLE_RATE = 0.10  # 사용 불가 응답 비율이 이 이상이면 불안정
DOWN_UNAVAILABLE_RATE = 0.50      # 이 이상이면 중단
REPEAT_FAILURES = 3              # 최근 N건이 연속 사용 불가면 중단
REPEAT_CALLS = 3                 # 한 요청 안에서 같은 Tool·같은 입력이 N번 이상이면 반복 호출
MISSING_RUNTIME_REPEATS = 3
EXCESSIVE_REPLANS = 3            # 한 실행의 재계획이 이 횟수 이상이면 과다 (= 재계획 상한에 도달)
LLM_FAILURE_RATE = 0.10          # LLM 호출 실패 비율이 이 이상이면 LLM 이상
RECENT_ERRORS = 10

DEFINITIONS = {
    "measured_from": "api.request 이벤트 — 실제로 나간 외부 API 호출 (서버 캐시 적중은 포함하지 않음)",
    "agent": "agent.run.end · agent.replan · agent.guard · llm.call 이벤트 — 기간 안에 Agent 실행이 없으면 규칙은 '판정 불가'",
    "origins": "external_api(외부 API 장애) · agent(계획·반복·재계획·차단 규칙) · llm(GMS 호출 실패)",
    "success": "HTTP 상태 < 400",
    "unavailable": "429, 5xx, 598(시간 초과), 599(연결 실패·잘못된 응답)",
    "failure": "HTTP 상태 >= 400 (4xx 는 요청·대상 문제, unavailable 은 API 장애로 구분)",
    "p95": "nearest-rank 방식, 표본이 min_samples 이상일 때만 계산",
    "min_samples": MIN_SAMPLES,
    "thresholds": {"slow_p95_ms": SLOW_P95_MS, "degraded_unavailable_rate": DEGRADED_UNAVAILABLE_RATE,
                   "down_unavailable_rate": DOWN_UNAVAILABLE_RATE, "repeat_failures": REPEAT_FAILURES},
}


def classify(status):
    """ok | client_error | unavailable"""
    if status is None or status in (429, 598, 599) or status >= 500:
        return "unavailable"
    return "ok" if status < 400 else "client_error"


def percentile95(values):
    """nearest-rank p95. 값이 없으면 None."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(ceil(0.95 * len(ordered)) - 1, 0)]


def hour_start(dt):
    return dt.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def _parse(ts):
    return datetime.fromisoformat(ts)


def _state(n, unavailable, p95, recent_statuses, min_samples):
    if n < min_samples:
        return "insufficient", [f"표본 {n}건 < 최소 {min_samples}건 — 상태를 판단하지 않습니다"]
    reasons = []
    rate = unavailable / n
    if len(recent_statuses) >= REPEAT_FAILURES and all(classify(s) == "unavailable" for s in recent_statuses[-REPEAT_FAILURES:]):
        return "down", [f"최근 {REPEAT_FAILURES}건 연속 사용 불가"]
    if rate >= DOWN_UNAVAILABLE_RATE:
        return "down", [f"사용 불가 응답 {rate:.0%} (기준 {DOWN_UNAVAILABLE_RATE:.0%} 이상)"]
    if rate >= DEGRADED_UNAVAILABLE_RATE:
        reasons.append(f"사용 불가 응답 {rate:.0%} (기준 {DEGRADED_UNAVAILABLE_RATE:.0%} 이상)")
    if p95 is not None and p95 >= SLOW_P95_MS:
        reasons.append(f"p95 {p95}ms (기준 {SLOW_P95_MS}ms 이상)")
    return ("degraded", reasons) if reasons else ("healthy", [])


def _agent_rules(rows, since):
    """F3020 Agent 규칙. 실행 종료 이벤트(agent.run.end)가 하나도 없으면 '이상 없음'이 아니라 '판정 불가'다.

    origin 으로 장애 출처를 구분한다: agent(계획·반복·재계획·차단 규칙), llm(GMS 호출), external_api 는 위 API 집계가 맡는다.
    """
    rows = [r for r in rows if _parse(r["ts"]) >= since]
    ends = [r for r in rows if r["event"] == "agent.run.end"]
    if not ends:
        reason = "기간 안에 Agent 실행 기록이 없어 판정할 수 없습니다"
        return ({"evaluable": False, "runs": 0}, [],
                [{"rule": "excessive_replanning", "label": "재계획 과다 (F3020)", "reason": reason},
                 {"rule": "unplanned_tool_call", "label": "계획에 없던 Tool 호출 (F3020)", "reason": reason}])

    # 진단(LLM 이 쓴 원인 설명)은 규칙 판정과 구분해서 따로 싣는다. 경고 수·anomalies 에는 섞지 않는다.
    diagnoses = [{"ts": r["ts"], "run_id": r["payload"].get("run_id"), "rules": r["payload"].get("rules") or [], "status": r["payload"].get("status"),
                  "text": r["payload"].get("text"), "error_code": r["payload"].get("error_code")}
                 for r in sorted((r for r in rows if r["event"] == "agent.diagnosis"), key=lambda r: r["ts"], reverse=True)[:5]]
    status = Counter(r["payload"].get("status") for r in ends)
    durations = [r["duration_ms"] for r in ends if r["duration_ms"] is not None]
    llm = [r for r in rows if r["event"] == "llm.call"]
    llm_failed = [r for r in llm if r["payload"].get("ok") is False]
    guards = Counter(r["payload"].get("kind") for r in rows if r["event"] == "agent.guard")
    summary = {
        "evaluable": True, "runs": len(ends), "by_status": dict(status),
        "replans_total": sum(r["payload"].get("replans") or 0 for r in ends),
        "tool_calls_total": sum(r["payload"].get("tool_calls") or 0 for r in ends),
        "avg_ms": round(sum(durations) / len(durations)) if durations else None, "p95_ms": percentile95(durations) if len(durations) >= MIN_SAMPLES else None,
        "guards": dict(guards), "diagnoses": diagnoses,
        "llm": {"calls": len(llm), "failures": len(llm_failed), "error_codes": dict(Counter(r["payload"].get("error_code") for r in llm_failed)),
                "avg_ms": round(sum(r["duration_ms"] for r in llm if r["duration_ms"] is not None) / max(1, sum(1 for r in llm if r["duration_ms"] is not None))) if llm else None},
    }

    anomalies = []
    for r in sorted((r for r in ends if (r["payload"].get("replans") or 0) >= EXCESSIVE_REPLANS), key=lambda r: r["ts"], reverse=True)[:5]:
        anomalies.append({"rule": "excessive_replanning", "severity": "warn", "source": "agent", "origin": "agent",
                          "message": f"한 실행에서 재계획이 {r['payload']['replans']}번 일어났습니다 (결과: {r['payload'].get('status')})",
                          "evidence": {"run_id": r["payload"].get("run_id"), "replans": r["payload"]["replans"], "status": r["payload"].get("status")}})
    if guards.get("unplanned_tool"):
        anomalies.append({"rule": "unplanned_tool_call", "severity": "critical", "source": "agent", "origin": "agent",
                          "message": f"계획에 없던 Tool 호출이 {guards['unplanned_tool']}번 차단되었습니다",
                          "evidence": {"count": guards["unplanned_tool"]}})
    if guards.get("duplicate_call"):
        anomalies.append({"rule": "repeated_tool_call", "severity": "warn", "source": "agent", "origin": "agent",
                          "message": f"같은 Tool·같은 입력의 반복 호출이 {guards['duplicate_call']}번 차단되었습니다",
                          "evidence": {"count": guards["duplicate_call"]}})
    if guards.get("tool_budget"):
        anomalies.append({"rule": "tool_budget_exceeded", "severity": "warn", "source": "agent", "origin": "agent",
                          "message": f"실행당 Tool 호출 한도를 넘겨 중단된 실행이 {guards['tool_budget']}건 있습니다",
                          "evidence": {"count": guards["tool_budget"]}})
    if len(llm) >= MIN_SAMPLES and len(llm_failed) / len(llm) >= LLM_FAILURE_RATE:
        anomalies.append({"rule": "llm_failures", "severity": "warn", "source": "gms", "origin": "llm",
                          "message": f"LLM 호출 {len(llm_failed) / len(llm):.0%}가 실패했습니다",
                          "evidence": {"failures": len(llm_failed), "calls": len(llm), "error_codes": summary["llm"]["error_codes"]}})
    return summary, anomalies, []


def summarize(rows, tool_rows, *, now, hours, sources, agent_events=0, agent_rows=None, retention=None, min_samples=MIN_SAMPLES):
    """rows: api.request 행 [{ts, source, status, duration_ms, message}], tool_rows: tool.call/tool.result 행,
    agent_rows: agent.run.end / agent.replan / agent.guard / llm.call 행 (Agent 규칙의 근거)."""
    since = hour_start(now) - timedelta(hours=hours - 1)
    buckets = [since + timedelta(hours=i) for i in range(hours)]
    index = {b: i for i, b in enumerate(buckets)}

    per, parsed = defaultdict(list), []
    for r in rows:
        ts = _parse(r["ts"])
        if ts < since:
            continue
        item = {**r, "_ts": ts}
        per[r["source"]].append(item)
        parsed.append(item)

    hourly = [{"hour_start": b.isoformat(), "requests": 0, "failures": 0} for b in buckets]
    apis, anomalies = [], []
    for source in sorted(set(sources) | set(per)):
        items = sorted(per.get(source, []), key=lambda i: i["_ts"])
        n = len(items)
        categories = [classify(i["status"]) for i in items]
        unavailable = categories.count("unavailable")
        ok = categories.count("ok")
        durations = [i["duration_ms"] for i in items if i["duration_ms"] is not None]
        p95 = percentile95(durations) if n >= min_samples else None
        state, reasons = _state(n, unavailable, p95, [i["status"] for i in items], min_samples)
        last = [i["status"] for i in items[-REPEAT_FAILURES:]]
        repeated_failures = n >= min_samples and len(last) == REPEAT_FAILURES and all(classify(s) == "unavailable" for s in last)

        series = [{"hour_start": b.isoformat(), "requests": 0, "failures": 0} for b in buckets]
        for item, category in zip(items, categories):
            slot = index.get(hour_start(item["_ts"]))
            if slot is not None:
                series[slot]["requests"] += 1
                hourly[slot]["requests"] += 1
                if category != "ok":
                    series[slot]["failures"] += 1
                    hourly[slot]["failures"] += 1

        apis.append({
            "source": source, "state": state, "reasons": reasons, "requests": n, "success": ok,
            "failures": n - ok, "unavailable": unavailable,
            "success_rate": round(ok / n, 4) if n else None, "failure_rate": round((n - ok) / n, 4) if n else None,
            "status_codes": dict(sorted(Counter(str(i["status"]) for i in items).items())),
            "avg_ms": round(sum(durations) / len(durations)) if durations else None, "p95_ms": p95,
            "last_success_at": max((i["ts"] for i, c in zip(items, categories) if c == "ok"), default=None),
            "last_failure_at": max((i["ts"] for i, c in zip(items, categories) if c != "ok"), default=None),
            "series": series,
        })

        if state != "insufficient":
            if p95 is not None and p95 >= SLOW_P95_MS:
                anomalies.append({"rule": "slow_response", "severity": "warn", "source": source, "origin": "external_api",
                                  "message": f"{source} 응답이 느립니다 (p95 {p95}ms)",
                                  "evidence": {"p95_ms": p95, "threshold_ms": SLOW_P95_MS, "samples": n}})
            if unavailable / n >= DEGRADED_UNAVAILABLE_RATE:
                anomalies.append({"rule": "failure_spike", "severity": "critical" if state == "down" else "warn", "source": source, "origin": "external_api",
                                  "message": f"{source} 사용 불가 응답이 {unavailable / n:.0%}입니다",
                                  "evidence": {"unavailable": unavailable, "samples": n}})
            if repeated_failures:
                anomalies.append({"rule": "repeated_failures", "severity": "critical", "source": source, "origin": "external_api",
                                  "message": f"{source} 요청이 {REPEAT_FAILURES}회 연속 실패했습니다",
                                  "evidence": {"last_statuses": last}})

    # F3020 규칙 ①: 같은 Tool 이 같은 입력으로 반복 호출됨. 한 요청 안에서만 센다 —
    # 판정 API 는 요청마다 같은 입력으로 get_dawn 을 부르는 것이 정상이므로 요청을 넘어 세면 오탐이 된다.
    calls = Counter()
    for t in tool_rows:
        if t["event"] == "tool.call" and t["request_id"] not in (None, "-"):
            calls[(t["request_id"], t["tool"], repr(sorted((t["payload"].get("args") or {}).items())))] += 1
    for (request_id, tool, _), count in calls.items():
        if count >= REPEAT_CALLS:
            anomalies.append({"rule": "repeated_tool_call", "severity": "warn", "source": tool, "origin": "agent",
                              "message": f"한 요청에서 {tool}이(가) 같은 입력으로 {count}번 호출되었습니다",
                              "evidence": {"tool": tool, "count": count, "request_id": request_id}})

    missing = sum(1 for t in tool_rows if t["event"] == "tool.result" and t["payload"].get("code") == "NO_RUNTIME")
    if missing >= MISSING_RUNTIME_REPEATS:
        anomalies.append({"rule": "missing_runtime", "severity": "info", "source": "tvmaze", "origin": "external_api",
                          "message": f"러닝타임이 없는 응답이 {missing}건 있었습니다 (해당 작품은 판단에서 제외됨)",
                          "evidence": {"count": missing}})

    agent, agent_anomalies, not_evaluable = _agent_rules(agent_rows or [], since)
    anomalies += agent_anomalies

    errors = sorted((i for i in parsed if classify(i["status"]) != "ok"), key=lambda i: i["_ts"], reverse=True)[:RECENT_ERRORS]
    states = [a["state"] for a in apis]
    if "down" in states or any(a["severity"] == "critical" for a in anomalies):
        overall = "critical"
    elif "degraded" in states or any(a["severity"] == "warn" for a in anomalies):
        overall = "warning"  # Agent 규칙 이상은 API 표본이 부족해도 드러난다
    elif all(s == "insufficient" for s in states):
        overall = "insufficient"
    else:
        overall = "ok"

    return {
        "generated_at": now.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "window": {"hours": hours, "since": since.isoformat(), "until": now.astimezone(timezone.utc).isoformat(timespec="seconds")},
        "overall": overall,
        "totals": {"requests": len(parsed), "failures": sum(1 for i in parsed if classify(i["status"]) != "ok")},
        "apis": apis, "hourly": hourly,
        "recent_errors": [{"ts": i["ts"], "source": i["source"], "status": i["status"], "category": classify(i["status"]),
                           "duration_ms": i["duration_ms"], "message": i["message"]} for i in errors],
        "anomalies": anomalies, "not_evaluable": not_evaluable, "agent": agent,
        "diagnosis": {"available": False, "reason": "LLM 미연결 — F3020은 이상으로 판정된 실행에만 LLM 진단을 붙이도록 요구하며, 이 단계에서는 규칙 판정만 제공합니다"},
        "retention": retention, "definitions": DEFINITIONS,
    }
