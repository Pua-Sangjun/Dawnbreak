"""F3009 대안 탐색(순수 계산): 같은 입력이면 항상 같은 결과이고, 모든 후보는 judge.py 의 판정을 통과한 것이다."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.agent import alternatives
from app.judge import judge

SEOUL = ZoneInfo("Asia/Seoul")
SUNRISE = datetime(2026, 11, 21, 7, 17, 38, tzinfo=SEOUL)
RUNTIMES = [49, 56, 52, 51, 53, 47, 42, 55]  # Stranger Things 시즌 1 (합계 405분)


def episodes(runtimes=RUNTIMES):
    return [{"season": 1, "number": i + 1, "name": f"E{i + 1}", "runtime": r} for i, r in enumerate(runtimes)]


def original(start="02:00", runtimes=RUNTIMES, sunrise=SUNRISE, day="2026-11-21"):
    h, m = map(int, start.split(":"))
    data = judge(episodes(runtimes), sunrise, datetime.fromisoformat(f"{day}T{h:02d}:{m:02d}:00+09:00"), tz=SEOUL)["data"]
    return {**data, "place": {"tz": "Asia/Seoul"}, "start_provided": True}


def explore(start="02:00", runtimes=RUNTIMES, locked=(), **kw):
    orig = original(start, runtimes, **kw)
    return orig, alternatives.explore(orig, episodes(runtimes), "Asia/Seoul", "2026-11-21", locked)


def by_id(result):
    return {c["id"]: c for c in result["candidates"]}


def test_original_is_unsatisfied_in_the_fixture():
    orig = original()
    assert orig["verdict"] == "FAILED" and orig["buffer_min"] == -88


def test_earlier_start_and_fewer_episodes_are_generated_and_hand_checkable():
    _, res = explore()
    c = by_id(res)
    # 시작을 앞당기기: 일출 07:17:38 − 405분 = 00:32:38 → 5분 격자로 00:30 (여유 2분, CAUTION). 여유 30분을 확보하는 00:00 (SUCCESS)
    assert c["alt-a1"]["changes"] == {"start": "00:30"} and c["alt-a1"]["judgement"]["verdict"] == "CAUTION" and c["alt-a1"]["judgement"]["buffer_min"] == 2
    assert c["alt-a2"]["changes"] == {"start": "00:00"} and c["alt-a2"]["judgement"]["verdict"] == "SUCCESS"
    # 회차 줄이기(시작 02:00 고정): 6화 = 308분 → 일출까지 9분 여유(CAUTION), 5화 = 261분 → 56분 여유(SUCCESS)
    assert c["alt-b1"]["changes"] == {"episodes": [1, 2, 3, 4, 5, 6], "season": 1} and c["alt-b1"]["judgement"]["verdict"] == "CAUTION"
    assert c["alt-b2"]["changes"] == {"episodes": [1, 2, 3, 4, 5], "season": 1} and c["alt-b2"]["judgement"]["verdict"] == "SUCCESS"
    assert [d["kind"] for d in res["dimensions"]] == ["earlier_start", "fewer_episodes", "other_date"]


def test_every_candidate_matches_an_independent_judge_run():
    orig, res = explore()
    for cand in res["candidates"]:
        ch = cand["changes"]
        start = datetime.fromisoformat(orig["start_at"]) if "start" not in ch else datetime.fromisoformat(f"2026-11-21T{ch['start']}:00+09:00")
        eps = [e for e in episodes() if "episodes" not in ch or e["number"] in ch["episodes"]]
        j = judge(eps, SUNRISE, start, tz=SEOUL)["data"]
        assert j["verdict"] == cand["judgement"]["verdict"] != "FAILED" and j["buffer_min"] == cand["judgement"]["buffer_min"]


def test_exploration_is_deterministic():
    assert explore()[1] == explore()[1]


def test_original_conditions_are_untouched_by_exploration():
    orig = original()
    snapshot = repr(orig)
    selected = episodes()
    before = repr(selected)
    alternatives.explore(orig, selected, "Asia/Seoul", "2026-11-21", ())
    assert repr(orig) == snapshot and repr(selected) == before


def test_safe_start_variant_is_skipped_when_it_would_fall_before_the_same_date():
    # 420분: 가능한 가장 늦은 시작은 00:15 (같은 날짜 안)이지만, 여유 30분을 확보하는 시작은 전날 23:45 라 날짜가 바뀌므로 만들지 않는다
    _, res = explore(runtimes=[60] * 7)
    starts = [c for c in res["candidates"] if c["kind"] == "earlier_start"]
    assert [c["id"] for c in starts] == ["alt-a1"] and starts[0]["changes"] == {"start": "00:15"}


@pytest.mark.parametrize("locked,absent,present", [
    (("start",), "earlier_start", "fewer_episodes"),
    (("episodes",), "fewer_episodes", "earlier_start"),
])
def test_locked_variables_are_never_varied(locked, absent, present):
    _, res = explore(locked=locked)
    kinds = {c["kind"] for c in res["candidates"]}
    assert absent not in kinds and present in kinds
    dim = {d["kind"]: d for d in res["dimensions"]}
    assert dim[absent] == {"kind": absent, "explored": False, "reason": "locked"}


def test_everything_locked_means_no_candidates_with_reasons():
    _, res = explore(locked=("start", "episodes"))
    assert res["candidates"] == []
    assert [(d["kind"], d["reason"]) for d in res["dimensions"]] == [("earlier_start", "locked"), ("fewer_episodes", "locked"), ("other_date", "date_not_adjustable")]


def test_other_date_is_reviewed_but_never_explored():
    _, res = explore()
    assert {"kind": "other_date", "explored": False, "reason": "date_not_adjustable"} in res["dimensions"]
    assert all("date" not in c["changes"] for c in res["candidates"])


def test_start_is_never_moved_before_the_same_date():
    # 12시간 Raid 를 02:00 에 시작: 일출 전에 끝내려면 전날 저녁에 시작해야 하므로(날짜가 바뀐다) 앞당기기 후보가 없다
    orig, res = explore(runtimes=[60] * 12)
    assert all(c["kind"] != "earlier_start" for c in res["candidates"])
    assert {"kind": "earlier_start", "explored": True, "reason": "same_date_limit"} in res["dimensions"]


def test_start_is_not_moved_across_a_sunrise():
    # 23:00 시작, 24시간 넘는 Raid: 일출 − 총 길이는 전날 일출 이전이라 앞당기면 마감(첫 일출)이 바뀐다
    sunrise = datetime(2026, 11, 22, 7, 18, tzinfo=SEOUL)
    orig = original("23:00", [60] * 25, sunrise=sunrise, day="2026-11-21")
    res = alternatives.explore(orig, episodes([60] * 25), "Asia/Seoul", "2026-11-21", ())
    assert {"kind": "earlier_start", "explored": True, "reason": "crosses_sunrise"} in res["dimensions"]


def test_single_episode_cannot_be_reduced():
    _, res = explore(start="07:10", runtimes=[49])
    dim = {d["kind"]: d for d in res["dimensions"]}
    assert dim["fewer_episodes"]["reason"] == "single_episode"


def test_not_even_the_first_episode_fits():
    _, res = explore(start="07:10")  # 일출까지 7분 — 49분짜리 첫 회도 안 된다
    dim = {d["kind"]: d for d in res["dimensions"]}
    assert dim["fewer_episodes"]["reason"] == "no_fit_even_one"
    assert any(c["kind"] == "earlier_start" for c in res["candidates"])  # 앞당기기는 가능하다


def test_unnumbered_episodes_cannot_be_expressed_as_a_range():
    orig = original()
    eps = episodes()
    eps[3]["number"] = None
    res = alternatives.explore(orig, eps, "Asia/Seoul", "2026-11-21", ())
    assert {d["kind"]: d["reason"] for d in res["dimensions"]}["fewer_episodes"] == "unnumbered_episodes"


def test_apply_text_names_only_the_changed_condition():
    _, res = explore()
    c = by_id(res)
    assert alternatives.apply_text(c["alt-a1"]) == "시작 시각을 00:30으로 바꿔서 다시 계산해 줘"
    assert alternatives.apply_text(c["alt-b1"]) == "회차를 1~6화로 줄여서 다시 계산해 줘"
    assert alternatives.apply_text({"changes": {"episodes": [1]}}) == "1화만 다시 계산해 줘"


def test_dst_transition_date_uses_real_instants():
    """미국 일광절약시간 시작일(2027-03-14)에도 후보는 UTC 순간 기준으로 계산된다."""
    ny = ZoneInfo("America/New_York")
    sunrise = datetime(2027, 3, 14, 7, 0, tzinfo=ny)  # EDT(UTC−4), 일출 11:00Z
    eps = [{"season": 1, "number": i + 1, "name": "x", "runtime": 60} for i in range(8)]
    start = datetime(2027, 3, 14, 1, 0, tzinfo=ny)  # 01:00 EST(UTC−5) = 06:00Z → 8시간이면 14:00Z 에 끝나 FAILED
    data = judge(eps, sunrise, start, tz=ny)["data"]
    assert data["verdict"] == "FAILED"
    res = alternatives.explore({**data, "place": {"tz": "America/New_York"}}, eps, "America/New_York", "2027-03-14", ())
    for cand in res["candidates"]:
        assert cand["judgement"]["verdict"] != "FAILED"


# ---- Phase 8.3: 일출 기준 날짜·시간대 경계, 재사용/재조회, 예산 ----
from app.agent.runs import AgentStop  # noqa: E402


class Probe:
    """search() 에 넣는 판정 호출 대역: 호출 종류를 센다. verify 는 get_dawn 재조회, reuse 는 원안 일출 재사용에 해당한다."""

    def __init__(self, tz, sunrise, fail_after=None):
        self.tz, self.sunrise, self.calls, self.fail_after = tz, sunrise, [], fail_after

    def _judge(self, alt, day):
        hh, mm = map(int, alt["conditions"]["start"].split(":"))
        start = datetime.combine(day, datetime.min.time().replace(hour=hh, minute=mm), self.tz)
        return {"judgement": judge(alt["resolved"]["selected"], self.sunrise, start, tz=self.tz)["data"]}

    def verify(self, alt):
        if self.fail_after is not None and self.calls.count("requery") >= self.fail_after:
            raise AgentStop()
        self.calls.append("requery")
        return self._judge(alt, self.day)

    def reuse(self, alt):
        self.calls.append("reuse")
        return self._judge(alt, self.day)


def run_search(start, runtimes, sunrise, day, tz_name="Asia/Seoul", fail_after=None, locked=()):
    tz = ZoneInfo(tz_name)
    eps = episodes(runtimes)
    data = judge(eps, sunrise, datetime.fromisoformat(f"{day}T{start}:00").replace(tzinfo=tz), tz=tz)["data"]
    orig = {**data, "place": {"tz": tz_name}, "start_provided": True}
    state = {"conditions": {"date": day, "start": start, "locked": list(locked)}, "resolved": {"selected": eps}}
    probe = Probe(tz, sunrise, fail_after)
    probe.day = datetime.fromisoformat(day).date()
    return alternatives.search(None, state, orig, probe.verify, probe.reuse), probe, state


def test_dawn_side_start_reuses_the_original_sunrise_for_every_candidate():
    rec, probe, _ = run_search("02:00", RUNTIMES, SUNRISE, "2026-11-21")
    assert len(rec["items"]) == 4 and set(probe.calls) == {"reuse"}                       # get_dawn 재조회 0
    assert {i["dawn"] for i in rec["items"]} == {"reused"}


def test_evening_start_requeries_for_earlier_start_but_reuses_for_fewer_episodes():
    """시작이 전날 저녁이면 마감 일출이 다른 날짜다: 앞당긴 시각이 낮일 수 있어 get_dawn 을 다시 조회하고, 시작이 같은 회차 대안은 재사용한다."""
    sunrise = datetime(2026, 11, 21, 7, 17, tzinfo=SEOUL)
    rec, probe, _ = run_search("23:30", [60] * 9, sunrise, "2026-11-20")                  # 540분: 23:30 시작이면 08:30 종료 → FAILED
    by_kind = {k: {i["dawn"] for i in rec["items"] if i["kind"] == k} for k in ("earlier_start", "fewer_episodes")}
    assert by_kind["earlier_start"] == {"requeried"} and by_kind["fewer_episodes"] == {"reused"}
    assert probe.calls.count("requery") == len([i for i in rec["items"] if i["kind"] == "earlier_start"]) >= 1
    for item in rec["items"]:                                                              # 날짜는 원안과 같고, 자정을 거슬러 넘지 않는다
        assert item["judgement"]["start_at"].startswith("2026-11-20") and item["judgement"]["verdict"] != "FAILED"


def test_midnight_is_never_crossed_backwards_and_the_date_is_kept():
    rec, probe, _ = run_search("02:00", [60] * 12, SUNRISE, "2026-11-21")                  # 12시간: 일출 전에 끝내려면 전날로 가야 한다
    assert all(i["kind"] != "earlier_start" for i in rec["items"])
    for item in rec["items"]:
        assert item["judgement"]["start_at"].startswith("2026-11-21")


def test_fixed_conditions_are_not_changed_by_search():
    rec, _, state = run_search("02:00", RUNTIMES, SUNRISE, "2026-11-21", locked=("start",))
    assert {i["kind"] for i in rec["items"]} == {"fewer_episodes"}                          # 잠근 시작 시각은 후보에 없다
    assert state["conditions"] == {"date": "2026-11-21", "start": "02:00", "locked": ["start"]} and len(state["resolved"]["selected"]) == 8


def test_dst_boundary_requeries_because_the_wall_clock_offset_changes():
    """2027-03-14 뉴욕: 03:30 EDT 시작, 앞당긴 01:00 은 EST 라 오프셋이 달라 재조회한다. 같은 EST 안(01:00 → 00:30)이면 재사용한다."""
    ny = ZoneInfo("America/New_York")
    sunrise = datetime(2027, 3, 14, 7, 0, tzinfo=ny)
    rec, probe, _ = run_search("03:30", [60] * 5, sunrise, "2027-03-14", "America/New_York")
    starts = [i for i in rec["items"] if i["kind"] == "earlier_start"]
    assert starts and {i["dawn"] for i in starts} == {"requeried"}
    assert all(i["judgement"]["verdict"] != "FAILED" for i in rec["items"])
    assert alternatives.same_sunrise_basis({"start_at": datetime(2027, 3, 14, 1, 30, tzinfo=ny).isoformat(), "sunrise_at": sunrise.isoformat(), "place": {"tz": "America/New_York"}}, "00:30") is True


def test_budget_limit_drops_only_the_unverifiable_candidates_and_keeps_the_rest():
    sunrise = datetime(2026, 11, 21, 7, 17, tzinfo=SEOUL)
    rec, probe, _ = run_search("23:30", [60] * 9, sunrise, "2026-11-20", fail_after=0)    # 재조회 예산이 없다
    assert {d["reason"] for d in rec["dropped"]} == {"tool_budget"} and all(i["kind"] == "fewer_episodes" for i in rec["items"]) and rec["items"]
    assert all(d["id"].startswith("alt-a") for d in rec["dropped"])


def test_final_verdict_matches_the_alternative_verdict_for_every_candidate():
    """제시한 대안의 판정과, 그 대안을 실제 조건으로 다시 판정한 결과가 같다."""
    rec, _, state = run_search("02:00", RUNTIMES, SUNRISE, "2026-11-21")
    for item in rec["items"]:
        ch = item["changes"]
        start = datetime.fromisoformat(f"2026-11-21T{ch.get('start', '02:00')}:00").replace(tzinfo=SEOUL)
        chosen = [e for e in state["resolved"]["selected"] if "episodes" not in ch or e["number"] in ch["episodes"]]
        final = judge(chosen, SUNRISE, start, tz=SEOUL)["data"]
        assert (final["verdict"], final["buffer_min"]) == (item["judgement"]["verdict"], item["judgement"]["buffer_min"])
