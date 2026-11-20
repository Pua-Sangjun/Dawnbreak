"""F3019: 실행 타임라인(실제 이벤트 순서)과 재계획 지점, 병렬 작업 묶음, 제외 사유, 복구 가능한 실패에만 재계획."""

import json
import time

import pytest

from app.tools import TVMAZE
from tests.conftest import RECORDED, FakeHttp, FakeLLM
from tests.test_agent import MSG, chat, flaky_search, good, tvmaze, world


def kinds(run):
    return [(e["kind"], e.get("name") or e.get("tool") or e.get("n")) for e in run["timeline"]]


def test_normal_run_has_an_ordered_timeline_without_replans(agent_client, fake_http):
    fake_http(*world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    tl = run["timeline"]
    assert [e["seq"] for e in tl] == list(range(len(tl)))                                           # 일어난 순서대로
    assert [e["at_ms"] for e in tl] == sorted(e["at_ms"] for e in tl)                              # 시간도 거꾸로 가지 않는다
    steps = [(e["name"], e["attempt"], e["status"]) for e in tl if e["kind"] == "step"]
    assert steps == [("analyze", 1, "done"), ("plan", 1, "done"), ("execute", 1, "done"), ("judge", 1, "done"), ("respond", 1, "done")]
    assert not [e for e in tl if e["kind"] in ("replan", "guard")]                                  # 정상 실행에는 재계획·차단 표시가 없다
    assert all(e["status"] in ("ok", "reused") for e in tl if e["kind"] == "tool" and e["tool"] != "get_night_weather")   # 날씨는 선택 작업 (녹화 데이터는 예보 범위 밖이라 NO_RESULT)
    assert {e["step"] for e in tl if e["kind"] == "tool" and e["tool"] != "get_dawn" and e["tool"] != "get_free_busy"} == {"execute"}
    assert {e["step"] for e in tl if e["kind"] == "tool" and e["tool"] in ("get_dawn", "get_free_busy")} == {"judge"}


def test_replan_point_is_recorded_where_it_happened_with_tool_and_failure_code(agent_client, fake_http):
    flaky, _ = flaky_search(2)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    tl = run["timeline"]
    replans = [e for e in tl if e["kind"] == "replan"]
    assert [(r["n"], r["tool"], r["code"], r["after"], r["reason"]) for r in replans] == [(1, "search_candidates", "UPSTREAM", "execute", "upstream_error"), (2, "search_candidates", "UPSTREAM", "execute", "upstream_error")]
    seq = [(e["kind"], e.get("name"), e.get("attempt"), e.get("status")) for e in tl if e["kind"] in ("step", "replan") and e.get("name") in (None, "plan", "execute")]
    # PLAN #1 → EXECUTE #1(실패) → REPLAN #1 → PLAN #2 → EXECUTE #2(실패) → REPLAN #2 → PLAN #3 → EXECUTE #3(성공)
    assert seq[:8] == [("step", "plan", 1, "done"), ("step", "execute", 1, "failed"), ("replan", None, None, None), ("step", "plan", 2, "done"),
                       ("step", "execute", 2, "failed"), ("replan", None, None, None), ("step", "plan", 3, "done"), ("step", "execute", 3, "done")]
    failed_calls = [e for e in tl if e["kind"] == "tool" and e["status"] == "failed" and e["tool"] == "search_candidates"]
    assert [(e["tool"], e["code"]) for e in failed_calls] == [("search_candidates", "UPSTREAM")] * 2


def test_timeline_matches_the_logged_events(agent_client, fake_http, events):
    flaky, _ = flaky_search(1)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    mine = [e for e in events if e["payload"].get("run_id") == run["id"]]
    assert len([e for e in run["timeline"] if e["kind"] == "replan"]) == len([e for e in mine if e["event"] == "agent.replan"]) == 1
    assert sorted(e["tool"] for e in run["timeline"] if e["kind"] == "tool" and not e["reused"]) == sorted(e["source"] for e in mine if e["event"] == "tool.call")
    assert len([e for e in run["timeline"] if e["kind"] == "step"]) == len([e for e in mine if e["event"] == "agent.step.start"])
    assert len(run["tool_calls"]) == len([e for e in run["timeline"] if e["kind"] == "tool"])      # 기존 tool_calls 와도 같다 (호환)
    assert run["steps"] and run["replans"] and run["plan"]                                          # 기존 필드는 그대로 있다


def test_replan_limit_is_the_last_entry_of_the_timeline(agent_client, fake_http):
    flaky, _ = flaky_search(50)
    fake_http(flaky, *world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    tl = run["timeline"]
    assert run["status"] == "failed" and run["error"]["code"] == "REPLAN_LIMIT"
    assert len([e for e in tl if e["kind"] == "replan"]) == 3
    limit = [e for e in tl if e["kind"] == "guard" and e["guard"] == "replan_limit"]
    assert len(limit) == 1 and limit[0]["tool"] == "search_candidates"
    assert tl.index(limit[0]) > max(i for i, e in enumerate(tl) if e["kind"] == "replan")           # 세 번째 재계획 뒤에 상한 도달


def test_independent_lanes_run_in_parallel_and_the_timeline_shows_the_overlap(agent_client, fake_http):
    class Slow(FakeHttp):
        def get_json(self, url, params=None):
            time.sleep(0.15)
            return super().get_json(url, params)

    from app import http_client

    slow = Slow(list(world()))
    http_client.set_http(slow)
    started = time.perf_counter()
    run = chat(agent_client(FakeLLM([good()])), MSG)
    elapsed = time.perf_counter() - started
    tl = {e["tool"]: e for e in run["timeline"] if e["kind"] == "tool" and e["tool"] in ("get_show_runtime", "search_places")}
    runtime_end = tl["get_show_runtime"]["at_ms"] + tl["get_show_runtime"]["duration_ms"]
    assert tl["search_places"]["at_ms"] < runtime_end                                               # 도시 조회가 작품 조회 체인이 끝나기 전에 시작했다
    assert run["status"] == "completed" and run["result"]["card"]["verdict"] == "SUCCESS"
    # 벽시계 시간 비교는 부하에 따라 흔들려서 단언하지 않는다. 겹침은 위의 타임라인(시작·종료 시각)이 구조적으로 보여 준다.
    assert elapsed < 0.15 * len(slow.calls) * 1.5                                                    # 느슨한 상한: 터무니없이 느려지지 않았는지만 본다


def test_parallel_lanes_still_honor_cancel(agent_client, fake_http):
    import threading

    gate = threading.Event()
    fake_http(*world())
    client = agent_client(FakeLLM([good()], gate=gate))
    sent = client.post("/api/chat", json={"message": MSG}).json()["run_id"]
    client.delete(f"/api/chat/runs/{sent}")
    gate.set()
    end = time.time() + 5
    while client.get(f"/api/chat/runs/{sent}").json()["status"] not in ("cancelled", "completed", "failed") and time.time() < end:
        time.sleep(0.01)
    assert client.get(f"/api/chat/runs/{sent}").json()["status"] == "cancelled"


def test_entries_open_at_cancel_time_are_closed_as_interrupted(agent_client, fake_http):
    """취소·시간 초과로 중단되면 진행 중이던 단계·Tool 항목을 '중단됨'으로 닫는다 (화면에 영원히 ‘호출 중’으로 남지 않는다)."""
    from app import http_client

    class Slow(FakeHttp):
        def get_json(self, url, params=None):
            time.sleep(0.4)
            return super().get_json(url, params)

    http_client.set_http(Slow(list(world())))
    client = agent_client(FakeLLM([good()]))
    run_id = client.post("/api/chat", json={"message": MSG}).json()["run_id"]
    end = time.time() + 5
    while time.time() < end:                                       # Tool 이 호출 중인 순간까지 기다렸다가 취소한다
        snap = client.get(f"/api/chat/runs/{run_id}").json()
        if any(e["kind"] == "tool" and e["status"] == "running" for e in snap["timeline"]):
            break
        time.sleep(0.01)
    client.delete(f"/api/chat/runs/{run_id}")
    while client.get(f"/api/chat/runs/{run_id}").json()["status"] not in ("cancelled", "completed", "failed") and time.time() < end:
        time.sleep(0.02)
    final = client.get(f"/api/chat/runs/{run_id}").json()
    assert final["status"] == "cancelled"
    assert not [e for e in final["timeline"] if e.get("status") == "running"]
    assert not [s for s in final["steps"] if s["status"] == "running"]          # 화면의 단계 목록도 '진행 중'으로 남지 않는다
    assert "interrupted" in [s["status"] for s in final["steps"]]
    assert [e for e in final["timeline"] if e.get("status") == "interrupted"]


def test_excluded_episodes_are_named_in_the_agent_answer(agent_client, fake_http):
    """러닝타임이 비어 있는 회차는 지어내지 않고 제외하며, 어느 회차를 왜 제외했는지 응답에 밝힌다 (Agent 전체 흐름)."""
    episodes = json.loads(json.dumps(RECORDED["tvmaze_episodes_2993"]))
    for e in episodes:
        if e["season"] == 1 and e["number"] == 2:
            e["runtime"] = None
    fake_http(*[r for r in world() if r[0] is not None][:1], tvmaze("/shows/2993/episodes", episodes), *world()[1:])
    run = chat(agent_client(FakeLLM([good()])), MSG)
    card = run["result"]["card"]
    assert run["status"] == "completed" and [e["number"] for e in card["judgement"]["excluded"]] == [2]
    assert card["judgement"]["total_runtime_min"] == 49 + 52 and card["judgement"]["episode_count"] == 2
    assert "2화는 러닝타임 정보가 없어 계산에서 제외했어요" in run["result"]["text"]


@pytest.mark.parametrize("scenario,code", [("details_missing", "NO_RESULT"), ("all_runtimes_missing", "NO_RUNTIME")])
def test_replan_only_happens_for_recoverable_failures(agent_client, fake_http, scenario, code):
    """다시 해도 같은 결과인 실패(대상 없음·러닝타임 없음)는 재계획하지 않고 안내하고 멈춘다."""
    if scenario == "details_missing":
        fake_http(tvmaze("/shows/2993", {"_status": 404}), *show_search_only(), *world()[4:])
    else:
        empty = [{**e, "runtime": None} for e in RECORDED["tvmaze_episodes_2993"]]
        fake_http(tvmaze("/shows/2993/episodes", empty), *world())
    run = chat(agent_client(FakeLLM([good()])), MSG)
    assert run["status"] == "failed" and run["error"]["code"] == code and run["replans"] == []
    assert not [e for e in run["timeline"] if e["kind"] == "replan"]


def show_search_only():
    return [(lambda u, p: u == f"{TVMAZE}/search/shows", RECORDED["tvmaze_search_stranger"])]
