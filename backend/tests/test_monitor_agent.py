"""F3020 Agent 규칙: 근거(Agent 이벤트)가 있을 때만 평가하고, 장애 출처를 구분하며, 없는 이상을 만들지 않는다."""

from datetime import datetime, timedelta, timezone

from app.monitor import summarize
from tests.conftest import FakeLLM
from tests.test_agent import MSG, chat, drain, good, world

NOW = datetime(2026, 11, 20, 12, 30, tzinfo=timezone.utc)


def ev(event, minutes_ago=5, ms=None, **payload):
    return {"request_id": "r", "ts": (NOW - timedelta(minutes=minutes_ago)).isoformat(timespec="milliseconds"), "event": event, "duration_ms": ms, "payload": payload}


def run_end(replans=0, status="completed", **kw):
    return ev("agent.run.end", ms=800, run_id=f"run-{replans}", status=status, replans=replans, tool_calls=5, **kw)


def monitor(agent_rows):
    return summarize([], [], now=NOW, hours=24, sources=["tvmaze"], agent_rows=agent_rows)


def rules(s):
    return {a["rule"]: a for a in s["anomalies"]}


def test_without_agent_runs_rules_stay_not_evaluable():
    s = monitor([])
    assert {x["rule"] for x in s["not_evaluable"]} == {"excessive_replanning", "unplanned_tool_call"}
    assert s["agent"] == {"evaluable": False, "runs": 0}
    only_guards = monitor([ev("agent.guard", kind="unplanned_tool")])      # 실행 종료 기록 없이 guard 만 있어도 근거 부족으로 본다
    assert only_guards["agent"]["evaluable"] is False and not only_guards["anomalies"]


def test_healthy_runs_make_rules_evaluable_without_anomalies():
    s = monitor([run_end(0), run_end(1), ev("llm.call", ms=900, ok=True, purpose="analyze")])
    assert s["not_evaluable"] == [] and s["anomalies"] == [] and s["overall"] == "insufficient"
    assert s["agent"]["runs"] == 2 and s["agent"]["replans_total"] == 1 and s["agent"]["llm"]["calls"] == 1


def test_excessive_replanning_triggers_at_cap_not_below():
    assert "excessive_replanning" not in rules(monitor([run_end(2)]))
    found = rules(monitor([run_end(3, status="failed", error_code="REPLAN_LIMIT")]))["excessive_replanning"]
    assert found["origin"] == "agent" and found["evidence"]["replans"] == 3 and found["evidence"]["status"] == "failed"


def test_unplanned_tool_is_critical_and_labelled_as_agent_fault():
    s = monitor([run_end(), ev("agent.guard", kind="unplanned_tool", tool="search_places")])
    found = rules(s)["unplanned_tool_call"]
    assert found["severity"] == "critical" and found["origin"] == "agent" and s["overall"] == "critical"


def test_duplicate_calls_and_budget_are_reported():
    s = monitor([run_end(), ev("agent.guard", kind="duplicate_call"), ev("agent.guard", kind="tool_budget")])
    assert {"repeated_tool_call", "tool_budget_exceeded"} <= set(rules(s))


def test_llm_failures_are_separate_from_external_api_faults():
    calls = [ev("llm.call", ms=100, ok=True) for _ in range(4)] + [ev("llm.call", ms=100, ok=False, error_code="TIMEOUT")]
    found = rules(monitor([run_end(), *calls]))["llm_failures"]
    assert found["origin"] == "llm" and found["evidence"]["error_codes"] == {"TIMEOUT": 1}
    few = [ev("llm.call", ms=100, ok=False, error_code="FAILED")] * 4       # 표본 부족이면 단정하지 않는다
    assert "llm_failures" not in rules(monitor([run_end(), *few]))


def test_events_outside_window_are_ignored():
    assert monitor([run_end(3)] and [ev("agent.run.end", minutes_ago=60 * 30, status="completed", replans=3)])["agent"]["evaluable"] is False


def test_real_runs_feed_the_monitor_endpoint(agent_client, fake_http):
    fake_http(*world())
    client = agent_client(FakeLLM([good()]))
    chat(client, MSG)
    drain(client)
    s = client.get("/api/monitor/summary").json()
    assert s["agent"]["evaluable"] is True and s["agent"]["runs"] == 1 and s["agent"]["by_status"] == {"completed": 1}
    assert s["not_evaluable"] == [] and "excessive_replanning" not in {a["rule"] for a in s["anomalies"]}
