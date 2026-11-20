"""F3009 전체 흐름: JUDGE 가 제약 불충족을 확인하면 → 재계획(원인 CONSTRAINT_UNSATISFIED) → 대안 탐색 계획 → JUDGE 로 대안 재검증 → 원안과 대안을 함께 응답."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.agent import alternatives
from app.judge import judge
from tests.conftest import FakeLLM, analysis
from tests.test_agent import chat, flaky_search, good, world

MSG = "Stranger Things season 1 in Seoul on 2026-11-20 starting 02:00"
FAILED_RAW = dict(episodes=(None, None), start=("02:00", "02:00"))   # 시즌 1 전체(405분)를 02:00 에 시작 → 일출 07:16:35 를 넘긴다


def failing(**override):
    return good(**{**FAILED_RAW, **override})


def tool_counts(run):
    out = {}
    for c in run["tool_calls"]:
        if not c["reused"]:
            out[c["tool"]] = out.get(c["tool"], 0) + 1
    return out


def test_failed_verdict_triggers_alternative_search_and_returns_original_plus_alternatives(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    card = run["result"]["card"]
    assert run["status"] == "completed" and card["verdict"] == "FAILED"                          # 원안은 그대로 FAILED
    assert card["judgement"]["start_at"].endswith("02:00:00+09:00") and card["judgement"]["episode_count"] == 8
    alt = card["alternatives"]
    assert [i["kind"] for i in alt["items"]] == ["earlier_start", "earlier_start", "fewer_episodes", "fewer_episodes"]
    assert all(i["verified"] and i["adopted"] is False and i["judgement"]["verdict"] != "FAILED" for i in alt["items"])
    text = run["result"]["text"]
    assert "Sunrise Breach" in text and "원안은 바뀌지 않았" in text and "대안 A" in text and "대안 D" in text
    assert [r["reason"] for r in run["replans"]] == ["constraint_unsatisfied"]


def test_alternatives_are_revalidated_with_the_real_judge_path(agent_client, fake_http):
    """제시된 대안의 판정은 원안과 같은 경로(get_dawn + judge.py)로 다시 계산한 값이고, 독립 계산과 일치한다."""
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    items = run["result"]["card"]["alternatives"]["items"]
    sunrise = datetime.fromisoformat(run["result"]["card"]["judgement"]["sunrise_at"])
    tz = ZoneInfo("Asia/Seoul")
    runtimes = [e["runtime"] for e in run["result"]["card"]["judgement"]["timeline"]]
    eps = [{"season": 1, "number": i + 1, "name": "x", "runtime": r} for i, r in enumerate(runtimes)]
    for item in items:
        ch = item["changes"]
        start = datetime.fromisoformat(f"2026-11-20T{ch['start']}:00+09:00") if "start" in ch else datetime.fromisoformat(run["result"]["card"]["judgement"]["start_at"])
        chosen = [e for e in eps if "episodes" not in ch or e["number"] in ch["episodes"]]
        expected = judge(chosen, sunrise, start, tz=tz)["data"]
        assert (item["judgement"]["verdict"], item["judgement"]["buffer_min"]) == (expected["verdict"], expected["buffer_min"])
    # 새벽(원안 시작과 마감 일출이 같은 날짜) 시작이라 일출 기준이 같다: 원안의 get_dawn 1회만 실제 호출하고 대안 4개는 모두 재사용한다
    assert tool_counts(run)["get_dawn"] == 1
    assert [c["reused"] for c in run["tool_calls"] if c["tool"] == "get_dawn"].count(True) == 4


def test_original_conditions_and_judgement_are_preserved(agent_client, fake_http):
    fake_http(*world())
    client = agent_client(FakeLLM([failing()]))
    run = chat(client, MSG)
    ctx = client.get("/api/chat/history").json()["context"]
    assert ctx["start"] == "02:00" and "episodes" not in ctx and ctx["season"] == 1                # 대안은 조건에 반영되지 않았다
    assert run["result"]["card"]["judgement"]["verdict"] == "FAILED" and run["result"]["card"]["draft"]["start"] == "02:00"


def test_timeline_shows_constraint_replan_plan_two_judge_two_in_real_order(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    tl = run["timeline"]
    flow = [(e["kind"], e.get("name"), e.get("attempt")) for e in tl if e["kind"] in ("step", "constraint", "replan", "alternatives")]
    assert flow == [("step", "analyze", 1), ("step", "plan", 1), ("step", "execute", 1), ("step", "judge", 1), ("constraint", None, None), ("replan", None, None),
                    ("step", "plan", 2), ("step", "judge", 2), ("alternatives", None, None), ("step", "respond", 1)]
    constraint = next(e for e in tl if e["kind"] == "constraint")
    assert constraint["code"] == "CONSTRAINT_UNSATISFIED" and constraint["verdict"] == "FAILED" and constraint["shortfall_min"] > 0
    replan = next(e for e in tl if e["kind"] == "replan")
    assert (replan["reason"], replan["code"], replan["after"], replan["n"]) == ("constraint_unsatisfied", "CONSTRAINT_UNSATISFIED", "judge", 1)
    judge1, judge2 = [e for e in tl if e["kind"] == "step" and e["name"] == "judge"]
    assert judge1["summary"].startswith("CONSTRAINT_UNSATISFIED") and judge1["status"] == "done" and judge2["summary"] == "대안 검증 · 4개 제시"
    plan2 = [e for e in tl if e["kind"] == "step" and e["name"] == "plan"][1]
    assert plan2["summary"] == "대안 탐색·재판정"
    assert not [e for e in tl if e["kind"] == "step" and e["name"] == "execute" and e["attempt"] == 2]   # 대안 탐색은 Tool 실행 없이 판정 엔진으로


def test_tool_results_are_reused_and_budget_is_kept(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    counts = tool_counts(run)
    assert counts["search_candidates"] == counts["get_show_details"] == counts["get_show_runtime"] == counts["search_places"] == 1   # 재계획이 앞선 조회를 되풀이하지 않는다
    assert sum(counts.values()) <= 12                                                                                                  # 실행당 Tool 예산 유지


def test_constraint_replan_is_distinguished_from_tool_failure_replan(agent_client, fake_http):
    flaky, _ = flaky_search(1)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    reasons = [(r["reason"]) for r in run["replans"]]
    assert reasons == ["upstream_error", "constraint_unsatisfied"]                              # 원인이 다르게 기록된다
    codes = [e["code"] for e in run["timeline"] if e["kind"] == "replan"]
    assert codes == ["UPSTREAM", "CONSTRAINT_UNSATISFIED"]


def test_no_constraint_entries_when_the_verdict_is_satisfied(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([good()])), "Stranger Things season 1 episodes 1-3 in Seoul on 2026-11-20 starting 23:00")
    assert run["result"]["card"]["verdict"] == "SUCCESS" and run["replans"] == []
    assert not [e for e in run["timeline"] if e["kind"] in ("constraint", "alternatives")] and run["result"]["card"]["alternatives"] is None


def test_replan_cap_blocks_the_alternative_search_but_still_answers(agent_client, fake_http):
    """Tool 실패로 재계획 상한(3회)을 다 쓴 뒤 제약 불충족이 확인되면, 대안을 탐색하지 않고 사유와 함께 원안 판정을 전한다."""
    flaky, _ = flaky_search(3)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    assert run["status"] == "completed" and run["result"]["card"]["verdict"] == "FAILED"
    assert [r["reason"] for r in run["replans"]] == ["upstream_error"] * 3                    # 4번째(제약) 재계획은 하지 않는다
    assert run["result"]["card"]["alternatives"]["blocked"] == "replan_limit" and run["result"]["card"]["alternatives"]["items"] == []
    assert "재계획 상한(3회)" in run["result"]["text"]
    guards = [e for e in run["timeline"] if e["kind"] == "guard"]
    assert guards and guards[-1]["guard"] == "replan_limit"
    assert tool_counts(run)["get_dawn"] == 1                                                   # 대안 재검증 호출 없음


def test_alternative_search_runs_once_and_does_not_repeat(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    assert len([e for e in run["timeline"] if e["kind"] == "constraint"]) == 1
    assert len([e for e in run["timeline"] if e["kind"] == "step" and e["name"] == "judge"]) == 2
    assert len([e for e in run["timeline"] if e["kind"] == "alternatives"]) == 1


def test_locked_condition_is_not_varied_and_the_reason_is_reported(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), "Stranger Things season 1 in Seoul on 2026-11-20 반드시 02:00 에 시작")
    alt = run["result"]["card"]["alternatives"]
    assert {i["kind"] for i in alt["items"]} == {"fewer_episodes"}
    assert {d["kind"]: d["reason"] for d in alt["dimensions"]}["earlier_start"] == "locked"


def test_no_alternative_explains_what_was_searched(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), "Stranger Things season 1 전체를 꼭 in Seoul on 2026-11-20 반드시 02:00 에 시작")
    text = run["result"]["text"]
    assert run["result"]["card"]["alternatives"]["items"] == [] and "맞는 대안이 없었어요" in text and "원안은 바뀌지 않았어요" in text
    assert "바꿀 수 없다고 한 조건" in text and "날짜는 바꾸지 않아요" in text
    assert run["status"] == "completed" and run["result"]["card"]["verdict"] == "FAILED"


def test_events_record_candidates_and_reason_without_user_text_or_secrets(agent_client, fake_http, events):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), MSG + " api_key=sk-ABCDEFGHIJKLMNOPQRSTUVWX")
    mine = [e for e in events if e["payload"].get("run_id") == run["id"]]
    constraint = [e for e in mine if e["event"] == "agent.constraint"]
    alts = [e for e in mine if e["event"] == "agent.alternatives"]
    assert len(constraint) == 1 and constraint[0]["payload"]["code"] == "CONSTRAINT_UNSATISFIED"
    assert alts[0]["payload"]["count"] == 4 and alts[0]["payload"]["adopted"] == [] and alts[0]["payload"]["kinds"][0] == "earlier_start"
    dumped = json.dumps([e["payload"] for e in mine if e["event"].startswith("agent.")], ensure_ascii=False)
    assert "starting 02:00" not in dumped and "sk-ABCD" not in dumped


def test_constraint_replan_is_not_reported_as_an_anomaly(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([failing()])), MSG)
    assert run["inspection"]["status"] == "ok" and run["diagnosis"] is None                     # 정상적인 제약 재계획은 이상 징후가 아니다


def test_choosing_an_alternative_next_turn_recomputes_only_the_changed_condition(agent_client, fake_http):
    fake_http(*world())
    client = agent_client(FakeLLM([failing(), analysis(start=("00:30", "00:30"))]))
    first = chat(client, MSG)
    a1 = next(i for i in first["result"]["card"]["alternatives"]["items"] if i["id"] == "alt-a1")
    second = chat(client, a1["apply_text"])
    assert second["result"]["card"]["verdict"] in ("CAUTION", "SUCCESS") and second["result"]["card"]["draft"]["start"] == "00:30"
    assert second["result"]["card"]["alternatives"] is None and second["replans"] == []        # 이제 제약을 만족하므로 대안 탐색은 없다


def test_alternative_text_is_not_added_for_a_run_without_start_time(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([good(start=(None, None), episodes=(None, None))])), "Stranger Things season 1 in Seoul on 2026-11-20")
    assert run["result"]["card"]["verdict"] is None and run["result"]["card"]["alternatives"] is None
