"""F3021 Planner/Worker/로깅 Agent 분리와 F3020 진단. 셀프 체크리스트 #14, #28~#30 의 확인 항목을 테스트로 옮긴 것이다.

Agent 별 LLM 호출은 FakeLLM 의 호출 기록으로 센다 (analyze_calls = Planner, worker_calls = Worker, diagnose_calls = 로깅 Agent).
"""

import json

import pytest

from app.agent import inspector, worker
from app.agent.llm import LLMError
from app.agent.runs import first_sentences
from app.tools import TVMAZE
from tests.conftest import RECORDED, FakeLLM, analysis, photon, sunrise
from tests.test_agent import MSG, chat, drain, flaky_search, good, make_ctx, show_routes, tools_called, world

KO_MSG = "기묘한 이야기 season 1 episodes 1-3 in Seoul on 2026-11-20 starting 23:00"
KO = dict(show_query=("기묘한 이야기", "기묘한 이야기"))


def korean_miss():
    """한글 제목 검색은 결과가 없고(404), 영문 제목은 정상 응답한다."""
    return (lambda u, p: u == f"{TVMAZE}/search/shows" and "기묘한" in p.get("q", ""), {"_status": 404})


def payloads(events, name):
    return [e["payload"] for e in events if e["event"] == name]


# ---- Worker: LLM 을 부르는 조건 / 부르지 않는 조건 ----

def test_normal_path_calls_worker_and_logger_llm_zero_times(agent_client, fake_http):
    fake_http(*world())
    llm = FakeLLM([good()])
    run = chat(agent_client(llm), MSG)
    assert run["status"] == "completed" and run["inspection"]["status"] == "ok" and run["diagnosis"] is None
    assert (len(llm.analyze_calls), len(llm.worker_calls), len(llm.diagnose_calls)) == (1, 0, 0)


def test_no_result_lets_worker_fix_free_argument_and_retry_same_tool(agent_client, fake_http, events):
    fake_http(korean_miss(), *world())
    llm = FakeLLM([good(**KO)], worker=[{"action": "retry", "query": "Stranger Things", "reason": "영어 원제로 검색"}])
    run = chat(agent_client(llm), KO_MSG)
    assert run["status"] == "completed" and run["replans"] == []                      # 재계획 없이 Worker 가 해결
    searches = [c for c in run["tool_calls"] if c["tool"] == "search_candidates"]
    assert [c["ok"] for c in searches] == [False, True]                                # 같은 Tool 을 인자만 고쳐 다시 불렀다
    assert llm.worker_calls == [{"tool": "search_candidates", "kind": "show", "tried": ["기묘한 이야기"], "failure": "NO_RESULT", "free": ["query"]}]
    decision = payloads(events, "agent.worker.decision")[0]
    assert decision["action"] == "retry" and decision["accepted"] is True and decision["changed"] == ["query"] and decision["reason"] == "영어 원제로 검색"
    assert run["result"]["card"]["draft"]["show_id"] == 2993


def test_fixed_arguments_are_never_changed(agent_client, fake_http, events):
    fake_http(korean_miss(), *world())
    llm = FakeLLM([good(**KO)], worker=[{"action": "retry", "query": "Stranger Things"}])
    chat(agent_client(llm), KO_MSG)
    tasks = payloads(events, "agent.plan")[0]["tasks"]
    assert {t["tool"]: (t["fixed"], t["free"]) for t in tasks}["get_show_runtime"] == (["show_id", "season"], [])
    # Worker 에게는 고칠 수 있는 인자 이름(free)만 알려 준다
    assert all(view["free"] == ["query"] for view in llm.worker_calls)


def test_worker_decision_on_fixed_argument_is_rejected(fake_http, events):
    """사용자가 값을 고정한 인자(free 에 없음)는 LLM 이 고치겠다고 해도 반영하지 않는다. 입력 규격은 맞는 값이라 이 가드만이 막는다."""
    ctx = make_ctx()
    task = {"id": "t1", "tool": "search_candidates", "kind": "show", "args": {"query": "Stranger Things"}, "free": [], "fixed": ["query"]}
    llm = FakeLLM(worker=[{"action": "retry", "query": "Another Show"}])
    assert worker._decide(ctx, llm, task, {"code": "NO_RESULT"}, ["Stranger Things"], 0) is None
    assert any(e["event"] == "agent.guard" and e["payload"]["kind"] == "fixed_arg_change" for e in events)
    assert worker.eligible(task, {"code": "NO_RESULT"}, 0, True) is False                       # free 가 없으면 LLM 을 부르지도 않는다


def test_worker_can_skip_an_optional_task_but_not_a_required_one(fake_http, monkeypatch, events):
    """현재 계획에는 '고칠 인자가 있는 선택 작업'이 없어 skip 은 확장 지점이다. 동작은 합성 작업으로 직접 검증한다."""
    monkeypatch.setitem(worker.HANDLERS, "opt", lambda ctx, task, state, resolved: {"task_failed": {"task": task["id"], "kind": "opt", "tool": task["tool"], "code": "NO_RESULT", "message": "m"}})
    base = {"id": "t9", "kind": "opt", "tool": "search_places", "args": {"query": "Q"}, "free": ["query"], "fixed": []}
    llm = FakeLLM(worker=[{"action": "skip", "reason": "없어도 된다"}])
    results = []
    assert worker._perform(make_ctx(), {**base, "optional": True}, {}, {}, llm, True, results) is None
    assert results[-1]["status"] == "skipped" and results[-1]["decision"] == "skip"
    results = []
    outcome = worker._perform(make_ctx(), {**base, "optional": False}, {}, {}, llm, True, results)
    assert outcome == {"unresolved": {"task": "t9", "kind": "opt", "tool": "search_places", "code": "NO_RESULT", "message": "m"}}
    assert results[-1]["status"] == "failed" and results[-1]["decision"] == "replan"


@pytest.mark.parametrize("raw", [{"action": "retry", "query": "기묘한 이야기"}, {"action": "retry", "query": ""}, {"action": "retry", "query": "x" * 300},
                                 {"action": "dance"}, {"action": "skip"}, "not a dict"])
def test_invalid_or_pointless_worker_decisions_fall_back_to_planner(agent_client, fake_http, raw):
    fake_http(korean_miss(), *world())
    llm = FakeLLM([good(**KO)], worker=[raw])
    run = chat(agent_client(llm), KO_MSG)
    assert run["status"] == "needs_input"                      # Planner 의 규칙: 다른 검색어가 없으니 사용자에게 되묻는다
    assert len([c for c in run["tool_calls"] if c["tool"] == "search_candidates"]) == 1


def test_worker_retries_are_capped_then_reported_to_planner(agent_client, fake_http, events):
    fake_http(korean_miss(), (lambda u, p: u == f"{TVMAZE}/search/shows", {"_status": 404}), *world())
    llm = FakeLLM([good(**KO)], worker=[{"action": "retry", "query": "A"}, {"action": "retry", "query": "B"}, {"action": "retry", "query": "C"}])
    run = chat(agent_client(llm), KO_MSG)
    assert len(llm.worker_calls) == 2 and len([c for c in run["tool_calls"] if c["tool"] == "search_candidates"]) == 3  # 최초 1 + 재시도 2
    assert run["status"] == "needs_input"
    kinds = [(p["sender"], p["receiver"], p["kind"]) for p in payloads(events, "agent.msg")]
    assert ("worker", "planner", "replan_request") in kinds


def test_worker_retry_budget_and_tried_queries_carry_across_replans(agent_client, fake_http):
    """Planner 가 재계획으로 검색어 변형을 바꿔도 Worker LLM 재시도는 실행당 작업 종류별 2회까지이고, 이미 시도한 검색어를 다시 알려 준다."""
    fake_http((lambda u, p: u == f"{TVMAZE}/search/shows", {"_status": 404}), *world())
    llm = FakeLLM([good(show_query=("기묘한 이야기 시즌 1 시리즈", "기묘한 이야기"))], worker=[{"action": "retry", "query": "Q1"}, {"action": "retry", "query": "Q2"}, {"action": "retry", "query": "Q3"}])
    run = chat(agent_client(llm), "기묘한 이야기 시즌 1 시리즈 season 1 episodes 1-3 in Seoul on 2026-11-20 starting 23:00")
    assert len(llm.worker_calls) == 2                                                       # 변형이 둘이라 두 번 실패했지만 LLM 은 모두 합쳐 2번만
    assert run["replans"] and run["replans"][0]["reason"] == "no_result_next_query"
    assert llm.worker_calls[1]["tried"] == ["기묘한 이야기 시즌 1 시리즈", "Q1"]                 # 두 번째 문의에는 이미 시도한 검색어가 모두 들어 있다
    assert [c["tool"] for c in run["tool_calls"]].count("search_candidates") == 4           # 최초, Q1, Q2, 그리고 Planner 의 다음 변형(이쪽은 LLM 없이)
    assert run["status"] == "needs_input"


def test_skip_is_only_accepted_for_optional_tasks(agent_client, fake_http, events):
    fake_http(korean_miss(), *world())
    run = chat(agent_client(FakeLLM([good(**KO)], worker=[{"action": "skip", "reason": "건너뛰자"}])), KO_MSG)
    assert run["status"] == "needs_input"                      # 필수 작업이라 건너뛰지 않는다
    assert payloads(events, "agent.worker.decision")[0]["accepted"] is False


def test_worker_llm_failure_falls_back_to_planner_rules(agent_client, fake_http):
    fake_http(korean_miss(), *world())
    llm = FakeLLM([good(show_query=("기묘한 이야기 시즌 1", "기묘한 이야기"))], worker=[LLMError("TIMEOUT")])
    run = chat(agent_client(llm), "기묘한 이야기 시즌 1 season 1 episodes 1-3 in Seoul on 2026-11-20 starting 23:00")
    assert len(llm.worker_calls) == 2 and run["status"] == "needs_input"      # 검색어 변형마다 한 번씩 물었고, 두 번 다 실패해 Planner 규칙으로 처리했다
    assert [c["tried"] for c in llm.worker_calls] == [["기묘한 이야기 시즌 1"], ["기묘한 이야기 시즌 1", "기묘한 이야기"]]   # 시도한 검색어가 누적된다


@pytest.mark.parametrize("scenario", ["upstream", "missing_args", "ambiguous_show", "ambiguous_place"])
def test_worker_llm_is_not_called_for_fatal_missing_or_ambiguous(agent_client, fake_http, scenario):
    """치명적 실패(UPSTREAM)·필수 인자 누락·모호함은 규칙으로 처리하고 Worker 의 LLM 을 부르지 않는다."""
    if scenario == "upstream":
        flaky, _ = flaky_search(50)
        fake_http(flaky, *world())
        llm, msg = FakeLLM([good()]), MSG
    elif scenario == "missing_args":
        fake_http(*world())
        llm, msg = FakeLLM([analysis(show_query=("Stranger Things", "Stranger Things"))]), "Stranger Things 보고 싶어"
    elif scenario == "ambiguous_show":
        fake_http(*world())
        llm, msg = FakeLLM([good(show_query=("Stranger", "Stranger"))]), "Stranger season 1 in Seoul on 2026-11-20 at 23:00"
    else:
        two = {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"name": "Springfield", "state": "Illinois", "country": "US", "type": "city"}, "geometry": {"coordinates": [-89.65, 39.80]}},
            {"type": "Feature", "properties": {"name": "Springfield", "state": "Massachusetts", "country": "US", "type": "city"}, "geometry": {"coordinates": [-72.59, 42.10]}}]}
        fake_http(*show_routes(), (lambda u, p: "photon" in u, two))
        llm, msg = FakeLLM([good(place_query=("Springfield", "Springfield"))]), "Stranger Things season 1 Springfield 2026-11-20 23:00"
    chat(agent_client(llm), msg)
    assert llm.worker_calls == []


@pytest.mark.parametrize("enabled, expected_status, expected_replans, expected_llm_calls", [
    (False, "needs_input", 0, 1),
    (True, "completed", 0, 2),
])
def test_worker_toggle_in_isolation(agent_client, fake_http, events, enabled, expected_status, expected_replans, expected_llm_calls):
    fake_http(korean_miss(), *world())
    llm = FakeLLM([good(**KO)], worker=[{"action": "retry", "query": "Stranger Things"}])
    client = agent_client(llm, worker_llm=enabled, verifier=True)
    run = chat(client, KO_MSG)
    drain(client)
    assert run["status"] == expected_status
    assert len(run["replans"]) == expected_replans
    assert len(llm.analyze_calls) + len(llm.worker_calls) + len(llm.diagnose_calls) == expected_llm_calls
    end = next(e for e in events if e["event"] == "agent.run.end" and e["payload"]["run_id"] == run["id"])
    print(f"Worker={enabled}: status={run['status']}, replans={len(run['replans'])}, llm={expected_llm_calls}, duration_ms={end['duration_ms']}")


def test_retried_query_requires_exact_title_match(agent_client, fake_http):
    """LLM 이 고친 검색어가 결과 하나만 돌려줘도, 제목이 정확히 맞지 않으면 임의로 확정하지 않고 묻는다."""
    one = [{"score": 1, "show": {"id": 111, "name": "Stranger Danger", "premiered": "2001-01-01", "genres": []}}]
    fake_http(korean_miss(), (lambda u, p: u == f"{TVMAZE}/search/shows" and p.get("q") == "Stranger Things", one), *world())
    run = chat(agent_client(FakeLLM([good(**KO)], worker=[{"action": "retry", "query": "Stranger Things"}])), KO_MSG)
    assert run["status"] == "needs_input" and run["result"]["card"]["options"][0]["label"].startswith("Stranger Danger")


# ---- Agent 간 메시지 형식과 LLM 판단 이벤트 (체크리스트 #14, #29) ----

def test_agents_exchange_structured_messages_that_are_logged(agent_client, fake_http, events):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    mine = [e for e in events if e["payload"].get("run_id") == run["id"]]   # 다른 실행의 늦은 이벤트가 섞이지 않게 이 실행만 본다
    msgs = payloads(mine, "agent.msg")
    assert [(m["sender"], m["receiver"], m["kind"]) for m in msgs] == [("planner", "worker", "task_list"), ("worker", "planner", "task_results"), ("logger", "planner", "verification")]
    tasks = msgs[0]["tasks"]
    assert [t["tool"] for t in tasks] == ["search_candidates", "get_show_details", "get_show_runtime", "search_places", "get_night_weather", "get_dawn", "get_free_busy"]
    assert all(set(t) == {"id", "tool", "fixed", "free"} for t in tasks)                       # 인자 값은 메시지에 없다
    assert all(set(r) == {"id", "status", "code", "retries", "decision"} for r in msgs[1]["results"])
    assert msgs[2]["status"] == "ok"
    assert "Stranger" not in json.dumps(msgs)


def test_llm_intent_decision_is_logged_with_reason(agent_client, fake_http, events):
    fake_http(*world())
    raw = good()
    raw["intent_reason"] = "작품·도시·날짜가 모두 있어 정주행 계획 요청으로 분류"
    chat(agent_client(FakeLLM([raw])), MSG)
    event = payloads(events, "agent.analyze")[0]
    assert event["intent"] == "plan_raid" and event["reason"] == "작품·도시·날짜가 모두 있어 정주행 계획 요청으로 분류"


# ---- 로깅 Agent: 검증(규칙) → Planner 재구성 / 진단(LLM) ----

def test_inspector_reports_not_evaluable_without_evidence():
    assert inspector.inspect_events([])["status"] == "not_evaluable"
    assert inspector.inspect_run(None, "run-x")["status"] == "not_evaluable"
    broken = inspector.inspect_run(lambda run_id: 1 / 0, "run-x")
    assert broken["status"] == "not_evaluable" and "읽지 못해" in broken["reason"]


def test_run_without_log_source_is_not_evaluable_and_not_diagnosed(agent_client, fake_http):
    fake_http(*world())
    llm = FakeLLM([good()])
    client = agent_client(llm)
    client.app.state.runs.events = None
    run = chat(client, MSG)
    assert run["status"] == "completed" and run["inspection"]["status"] == "not_evaluable" and run["diagnosis"] is None
    assert llm.diagnose_calls == []


def test_repeated_calls_and_excessive_replanning_are_flagged_and_diagnosed(agent_client, fake_http, events):
    flaky, _ = flaky_search(3)
    fake_http(flaky, *world())
    llm = FakeLLM([good()])
    run = chat(agent_client(llm), MSG)
    assert run["status"] == "completed"                                                           # 판정 결과는 그대로
    assert {f["rule"] for f in run["inspection"]["findings"]} == {"repeated_tool_call", "excessive_replanning"}
    assert len(llm.diagnose_calls) == 1                                                           # 이상으로 판정한 실행에만 LLM 진단
    assert run["diagnosis"] == {"status": "ok", "text": "Worker 가 같은 Tool 을 반복 호출했습니다."}
    summary = llm.diagnose_calls[0]
    assert summary["replans"] and "message" not in json.dumps(summary) and "Stranger" not in json.dumps(summary)  # 사용자 문장·작품 이름은 보내지 않는다
    diag = payloads(events, "agent.diagnosis")[0]
    assert diag["status"] == "ok" and set(diag["rules"]) == {"repeated_tool_call", "excessive_replanning"}


def test_diagnosis_is_stored_separately_and_not_counted_as_warning(agent_client, fake_http):
    flaky, _ = flaky_search(3)
    fake_http(flaky, *world())
    client = agent_client(FakeLLM([good()]))
    chat(client, MSG)
    drain(client)
    s = client.get("/api/monitor/summary").json()
    assert {a["rule"] for a in s["anomalies"] if a["origin"] == "agent"} >= {"excessive_replanning"}
    assert all("진단" not in a["message"] for a in s["anomalies"])                                    # 진단 문장은 경고에 섞이지 않는다
    assert s["agent"]["diagnoses"][0]["status"] == "ok" and s["agent"]["diagnoses"][0]["text"]


def test_diagnosis_failure_keeps_detection_and_result(agent_client, fake_http):
    flaky, _ = flaky_search(3)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([good()], diagnosis=LLMError("TIMEOUT"))), MSG)
    assert run["status"] == "completed" and run["inspection"]["status"] == "anomaly"
    assert run["diagnosis"] == {"status": "failed", "error_code": "TIMEOUT"}


def test_diagnosis_is_limited_to_three_sentences(agent_client, fake_http):
    flaky, _ = flaky_search(3)
    fake_http(flaky, *world())
    long = "첫째입니다. 둘째입니다. 셋째입니다. 넷째입니다. 다섯째입니다."
    run = chat(agent_client(FakeLLM([good()], diagnosis=long)), MSG)
    assert run["diagnosis"]["text"] == "첫째입니다. 둘째입니다. 셋째입니다."
    assert first_sentences("한 문장", 3) == "한 문장"
    assert first_sentences("**planner** 쪽 `search_candidates` 문제입니다.") == "planner 쪽 search_candidates 문제입니다."  # 마크다운 기호 제거


def test_verification_anomaly_with_an_identical_rebuild_does_not_replan_again(agent_client, fake_http, monkeypatch, events):
    """로깅 Agent 가 이상으로 판단하면 Planner 가 작업 목록을 다시 구성해 본다. 구성한 목록이 남은 작업과 같으면 재계획하지 않는다(카운터 소모·같은 계획 반복 없음)."""
    monkeypatch.setattr(inspector, "REPEAT_CALLS", 2)
    flaky, _ = flaky_search(2)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    assert run["status"] == "completed" and run["inspection"]["status"] == "anomaly"
    assert [r["reason"] for r in run["replans"]] == ["upstream_error", "upstream_error"]            # 검증 때문에 늘어난 재계획이 없다
    mine = [e for e in events if e["payload"].get("run_id") == run["id"]]
    rebuild = [m for m in payloads(mine, "agent.msg") if m["kind"] == "rebuild"]
    assert len(rebuild) == 1 and rebuild[0]["changed"] is False and rebuild[0]["sender"] == "planner"
    assert len(payloads(mine, "agent.plan")) == 3                                                    # 최초 + 재계획 2번 (검증이 만든 계획은 없다)


def test_verification_anomaly_with_a_different_rebuild_makes_planner_replan(agent_client, fake_http, monkeypatch, events):
    """재구성한 작업 목록이 다르면 재계획한다. 실제 실행에서는 이런 목록이 나오지 않아(남은 작업은 항상 같다) 재구성 결과를 바꿔 경로를 검증한다."""
    from app.agent import planner

    monkeypatch.setattr(inspector, "REPEAT_CALLS", 2)
    original = planner.make_tasks
    extra = {"id": "tx", "kind": "schedule", "tool": "get_free_busy", "args": {}, "fixed": [], "free": [], "purpose": "x", "optional": True, "via": "judge"}
    monkeypatch.setattr(planner, "make_tasks", lambda state: original(state) + ([extra] if state.get("verify_acted") else []))
    flaky, _ = flaky_search(2)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    assert run["status"] == "completed"
    assert [r["reason"] for r in run["replans"]] == ["upstream_error", "upstream_error", "verify_repeated_tool_call"]
    mine = [e for e in events if e["payload"].get("run_id") == run["id"]]
    assert [m["changed"] for m in payloads(mine, "agent.msg") if m["kind"] == "rebuild"] == [True]      # 같은 이상으로 또 재구성하지는 않는다


def test_every_planned_task_is_either_optional_or_has_no_free_argument():
    """Worker 의 skip 은 '고칠 인자가 있는 선택 작업'에서만 가능하다. 지금 계획에는 그런 작업이 없어 실제 실행에서 skip 이 일어나지 않는다(확장 지점)."""
    from app.agent import planner

    base = {"conditions": {"show_query": "Dark", "place_query": "Seoul", "date": "2026-11-21", "start": "23:00"}, "resolved": {}, "analysis": {"intent": "plan_raid"}, "variant_index": {}}
    tasks = planner.make_tasks(base)
    assert tasks and not [t for t in tasks if t.get("optional") and t["free"]]
    assert {t["kind"] for t in tasks if t.get("optional")} == {"weather", "schedule"}


def test_verifier_switch_off_skips_mid_run_rebuild_but_final_inspection_remains(agent_client, fake_http, monkeypatch):
    monkeypatch.setattr(inspector, "REPEAT_CALLS", 2)
    flaky, _ = flaky_search(2)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([good()]), verifier=False), MSG)
    assert all(not r["reason"].startswith("verify_") for r in run["replans"])
    assert run["inspection"]["status"] == "anomaly"


def test_unplanned_tool_call_is_blocked_flagged_and_planner_gets_one_chance(agent_client, fake_http, monkeypatch, events):
    fake_http(*world())
    from app.agent import executor

    def rogue(ctx, task, state, resolved):
        executor.call_tool(ctx, "search_places", {"query": "Seoul"})      # ask_info 의 계획에 없는 Tool
    monkeypatch.setitem(worker.HANDLERS, "details", rogue)
    llm = FakeLLM([analysis("ask_info", show_query=("Stranger Things", "Stranger Things"))])
    run = chat(agent_client(llm), "Stranger Things 몇 시즌?")
    assert run["status"] == "failed" and run["error"]["code"] == "UNPLANNED_TOOL"
    assert [r["reason"] for r in run["replans"]] == ["verify_unplanned_tool_call"]                  # 처음 한 번은 Planner 가 재구성
    assert "search_places" not in tools_called(events)                                               # 실제로는 호출되지 않았다
    assert {f["rule"] for f in run["inspection"]["findings"]} == {"unplanned_tool_call"}
    assert len(llm.diagnose_calls) == 1


def test_first_sentences_edge_cases():
    assert first_sentences("") == ""
    assert first_sentences("하나. 둘! 셋? 넷.", 3) == "하나. 둘! 셋?"
