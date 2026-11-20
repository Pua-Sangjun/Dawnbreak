"""F3009: 제약을 충족하지 못하면(JUDGE 가 FAILED) 대안 후보를 탐색하고 판정을 다시 해서 원안과 함께 제시한다.

설계 기준 (docs/AGENT_DESIGN.md §9)
- 원안(대화 조건·판정)은 절대 덮어쓰지 않는다. 대안은 '제안'이고, 사용자가 고르기 전에는 조건에 반영하지 않는다.
- 불변: 작품·시즌, 도시(시간대), 날짜, 제약 규칙(일출 전 종료).
- 조정 가능: ① 시작 시각(같은 날짜 안에서 앞당기는 방향만) ② 회차 범위(고른 회차의 앞부분만 남기는 방향만).
- 잠금: 사용자가 시작 시각·회차를 바꿀 수 없다고 명시했으면(locked) 그 변수는 탐색하지 않는다.
- 날짜 변경(후보 C)은 탐색하지 않는다: 변경을 허용한다는 근거가 요구사항·대화에 없고, 마감이 '시작 이후 첫 일출'이라 날짜를 바꿔도 밤의 길이가 거의 같아 대안이 되지 못한다.
- 후보 생성은 결정론적이다(5분 격자, 사전 순서). 모든 후보는 judge.py 로 걸러낸 뒤(1차), 제시하는 후보는 기존 판정 경로(get_dawn + judge.py)로 다시 검증한다(2차).
- 1차는 이미 확보한 Tool 결과(원안의 일출 시각)만 쓰므로 Tool 호출이 없다. 2차는 제시하는 후보 수만큼의 get_dawn(HTTP 캐시 적중) 이며 실행당 Tool 예산 안에서 센다.
"""

import copy
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from ..judge import judge
from .runs import AgentStop

GRID_MIN = 5            # 시작 시각 후보의 격자(분)
SUNRISE_MARGIN_MIN = 15  # 하루 전 일출을 '원안 일출 − 24시간'으로 근사할 때의 여유 (일출 시각은 하루에 몇 분씩만 달라진다)

LABELS = {"earlier_start": "시작 시각을 앞당기면", "fewer_episodes": "회차를 줄이면", "other_date": "다른 날짜"}
REASON_TEXT = {
    "locked": "사용자가 바꿀 수 없다고 한 조건이라 탐색하지 않았어요",
    "same_date_limit": "같은 날짜 00:00 이전으로는 앞당길 수 없어요 (날짜는 바꾸지 않아요)",
    "crosses_sunrise": "그렇게 앞당기면 앞선 일출을 지나 마감이 바뀌어요",
    "no_gain": "앞당길 수 있는 시각이 없어요",
    "no_fit_even_one": "첫 회만으로도 일출 전에 끝나지 않아요",
    "single_episode": "회차가 하나뿐이라 줄일 수 없어요",
    "unnumbered_episodes": "회차 번호가 없는 에피소드가 있어 범위로 나타낼 수 없어요",
    "date_not_adjustable": "날짜는 바꾸지 않아요 (바꿔도 밤의 길이가 거의 같아 대안이 되지 않고, 변경을 허용한다는 근거도 없어요)",
    "replan_limit": "재계획 상한(3회)에 이르러 대안을 탐색하지 못했어요",
    "no_dawn": "그 지역·날짜의 일출 정보가 없어 계산하지 못했어요",
    "verify_failed": "다시 검증하지 못해 제시하지 않았어요",
    "tool_budget": "Tool 호출 한도 때문에 다시 검증하지 못했어요",
}


def eligible(state, judgement):
    """JUDGE 결과가 제약 불충족이고 대안을 계산할 근거(시작 시각·회차·도시)가 있을 때만."""
    r = state.get("resolved", {})
    return bool(state["analysis"]["intent"] == "plan_raid" and judgement.get("verdict") == "FAILED" and judgement.get("start_provided")
                and r.get("selected") and r.get("place") and not state.get("alt_done"))


def constraint_info(judgement):
    return {"verdict": judgement["verdict"], "shortfall_min": abs(judgement["buffer_min"]), "sunrise_at": judgement["sunrise_at"], "finish_at": judgement["finish_at"]}


def _floor(dt, tz):
    local = dt.astimezone(tz)
    return local.replace(minute=local.minute - local.minute % GRID_MIN, second=0, microsecond=0)


def _summary(judged):
    return {k: judged[k] for k in ("verdict", "start_at", "finish_at", "sunrise_at", "buffer_min", "time_to_sunrise_min", "total_runtime_min", "episode_count")}


def _hhmm(dt, tz):
    return dt.astimezone(tz).strftime("%H:%M")


def _earlier_start(original, selected, tz, day, locked):
    if "start" in locked:
        return [], {"kind": "earlier_start", "explored": False, "reason": "locked"}
    sunrise = datetime.fromisoformat(original["sunrise_at"])
    start0 = datetime.fromisoformat(original["start_at"])
    day_start = datetime.combine(day, time.min, tz)
    lower = max(day_start.astimezone(timezone.utc), sunrise.astimezone(timezone.utc) - timedelta(hours=24) + timedelta(minutes=SUNRISE_MARGIN_MIN))
    found = []

    def feasible(target):
        """target 이하의 격자 시각 중, 같은 날짜 안에서 judge.py 가 FAILED 로 보지 않는 가장 늦은 시각."""
        x = _floor(target, tz)
        for _ in range(6):  # 반올림·일광절약 경계에서 한두 칸 물러나 본다
            if x.astimezone(timezone.utc) < lower or x.astimezone(timezone.utc) >= start0.astimezone(timezone.utc):
                return None
            res = judge(selected, sunrise, x, tz=tz)
            if res["ok"] and res["data"]["verdict"] != "FAILED":
                return x, res["data"]
            x -= timedelta(minutes=GRID_MIN)
        return None

    latest = datetime.fromisoformat(original["latest_start_at"])
    first = feasible(latest)
    if first is None:
        floor_x = _floor(latest, tz)
        reason = "same_date_limit" if floor_x.astimezone(timezone.utc) < day_start.astimezone(timezone.utc) else "crosses_sunrise"
        return [], {"kind": "earlier_start", "explored": True, "reason": reason}
    x1, j1 = first
    found.append({"id": "alt-a1", "kind": "earlier_start", "label": "가능한 가장 늦은 시작", "changes": {"start": _hhmm(x1, tz)}, "judgement": _summary(j1)})
    if j1["verdict"] != "SUCCESS":  # 여유(CAUTION 경계) 이상을 확보하는 시각이 따로 있으면 하나 더 제시한다
        safe = feasible(datetime.fromisoformat(original["safe_start_at"]))
        if safe is not None and safe[0] < x1 and safe[1]["verdict"] == "SUCCESS":
            found.append({"id": "alt-a2", "kind": "earlier_start", "label": "여유를 확보하는 시작", "changes": {"start": _hhmm(safe[0], tz)}, "judgement": _summary(safe[1])})
    return found, {"kind": "earlier_start", "explored": True, "reason": None}


def _fewer_episodes(original, selected, tz, locked):
    if "episodes" in locked:
        return [], {"kind": "fewer_episodes", "explored": False, "reason": "locked"}
    if len(selected) < 2:
        return [], {"kind": "fewer_episodes", "explored": True, "reason": "single_episode"}
    if any(e.get("number") is None for e in selected):
        return [], {"kind": "fewer_episodes", "explored": True, "reason": "unnumbered_episodes"}
    sunrise = datetime.fromisoformat(original["sunrise_at"])
    start0 = datetime.fromisoformat(original["start_at"])
    best_ok, best_success = None, None
    for k in range(len(selected) - 1, 0, -1):  # 가장 많이 남기는 쪽부터 (앞부분만 남긴다)
        res = judge(selected[:k], sunrise, start0, tz=tz)
        if not res["ok"] or res["data"]["verdict"] == "FAILED":
            continue
        if best_ok is None:
            best_ok = (k, res["data"])
        if res["data"]["verdict"] == "SUCCESS":
            best_success = (k, res["data"])
            break
    if best_ok is None:
        return [], {"kind": "fewer_episodes", "explored": True, "reason": "no_fit_even_one"}

    def pack(i, label, k, data):
        numbers = [e["number"] for e in selected[:k]]
        return {"id": i, "kind": "fewer_episodes", "label": label, "changes": {"episodes": numbers, "season": selected[0].get("season")}, "judgement": _summary(data)}

    found = [pack("alt-b1", "가능한 가장 많은 회차", *best_ok)]
    if best_ok[1]["verdict"] != "SUCCESS" and best_success is not None and best_success[0] < best_ok[0]:
        found.append(pack("alt-b2", "여유를 확보하는 회차 수", *best_success))
    return found, {"kind": "fewer_episodes", "explored": True, "reason": None}


def explore(original, selected, tz_name, date_str, locked=()):
    """원안 판정(JudgeResponse 모양)과 선택한 회차에서 대안 후보를 만든다. Tool 호출 없음, 같은 입력이면 항상 같은 결과."""
    tz = ZoneInfo(tz_name)
    day = date.fromisoformat(date_str)
    locked = set(locked or ())
    a, a_dim = _earlier_start(original, selected, tz, day, locked)
    b, b_dim = _fewer_episodes(original, selected, tz, locked)
    c_dim = {"kind": "other_date", "explored": False, "reason": "date_not_adjustable"}  # 후보 C: 검토했으나 탐색하지 않는다
    return {"candidates": a + b, "dimensions": [a_dim, b_dim, c_dim]}


def signature(candidates):
    """같은 대안 집합을 다시 만들지 않기 위한 서명."""
    return sorted((c["kind"], tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in c["changes"].items()))) for c in candidates)


def _dst_stable(dt, tz):
    """벽시계 시각이 일광절약 전환(겹침·공백)에 걸리지 않는지. 걸리면 시각이 모호해 get_dawn 이 정한 해석을 다시 받아야 한다."""
    return dt.replace(fold=0).utcoffset() == dt.replace(fold=1).utcoffset() and dt.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None) == dt.replace(tzinfo=None)


def same_sunrise_basis(original, start_hhmm):
    """후보 시작 시각이 원안과 '같은 일출 기준'이라 get_dawn 결과를 재사용해도 되는지.

    원안의 시작과 마감 일출이 같은 날짜(자정 이후 새벽 시작)이면 [00:00, 일출) 전체가 밤이라, 그 안에서 앞당긴 시각의 마감 일출·낮/밤 판정이 같다.
    시작이 전날 저녁이면(날짜가 다른 마감) 앞당긴 시각이 낮일 수 있어 경고(DAYTIME_START)가 달라질 수 있으므로 다시 조회한다. 일광절약 경계도 다시 조회한다.
    """
    tz = ZoneInfo(original["place"]["tz"])
    start0 = datetime.fromisoformat(original["start_at"]).astimezone(tz)
    sunrise = datetime.fromisoformat(original["sunrise_at"]).astimezone(tz)
    if start0.date() != sunrise.date():
        return False
    hh, mm = map(int, start_hhmm.split(":"))
    cand = datetime.combine(start0.date(), time(hh, mm), tz)
    return _dst_stable(start0, tz) and _dst_stable(cand, tz) and start0.utcoffset() == cand.utcoffset()


def apply_text(candidate):
    """카드의 버튼이 보내는 문장. 다음 요청에서 ANALYZE 가 바뀐 조건만 뽑아 낸다 (대안은 사용자가 고를 때만 조건이 된다)."""
    ch = candidate["changes"]
    if "start" in ch:
        return f"시작 시각을 {ch['start']}으로 바꿔서 다시 계산해 줘"
    nums = ch["episodes"]
    return f"회차를 {nums[0]}~{nums[-1]}화로 줄여서 다시 계산해 줘" if len(nums) > 1 else f"{nums[0]}화만 다시 계산해 줘"


def search(ctx, state, original, verify, reuse):
    """대안 탐색 전체: 후보 생성(judge.py) → 제시할 후보를 기존 판정 경로로 재검증(verify) → 기록.

    verify(candidate_state): 시작 시각이 달라 일출 입력이 다른 후보를 기존 판정 경로(get_dawn + judge.py)로 검증. Tool 예산 안에서 세며, 한도에 닿으면 남은 후보는 검증하지 못한 것으로 둔다.
    reuse(candidate_state): 시작 시각이 원안과 같은 후보는 원안의 일출 결과를 재사용해 judge.py 로만 다시 판정(Tool 호출 없음).
    """
    cond, r = state["conditions"], state["resolved"]
    explored = explore(original, r["selected"], original["place"]["tz"], cond["date"], cond.get("locked") or [])
    items, dropped = [], []
    for cand in explored["candidates"]:
        alt = copy.deepcopy(state)
        if "start" in cand["changes"]:
            alt["conditions"]["start"] = cand["changes"]["start"]
        if "episodes" in cand["changes"]:
            keep = set(cand["changes"]["episodes"])
            alt["resolved"]["selected"] = [e for e in alt["resolved"]["selected"] if e.get("number") in keep]
        try:
            same_basis = "start" not in cand["changes"] or same_sunrise_basis(original, cand["changes"]["start"])
            res = reuse(alt) if same_basis else verify(alt)  # 일출 기준이 같으면 재사용, 달라지면 get_dawn 재조회
            cand["dawn"] = "reused" if same_basis else "requeried"
        except AgentStop:  # 예산·시간 한도: 이미 확인한 후보는 남기고 나머지는 검증하지 못한 것으로 둔다
            dropped.append({"id": cand["id"], "reason": "tool_budget"})
            continue
        j = res.get("judgement")
        if j is None or j["verdict"] == "FAILED":
            dropped.append({"id": cand["id"], "reason": "verify_failed"})
            continue
        cand["judgement"] = _summary(j)
        cand["verified"] = True
        cand["adopted"] = False  # 제안일 뿐이다 — 사용자가 고를 때 비로소 조건이 된다
        cand["apply_text"] = apply_text(cand)
        items.append(cand)
    dims = [dict(d, text=REASON_TEXT.get(d["reason"])) for d in explored["dimensions"]]
    return {"explored": True, "items": items, "dropped": dropped, "dimensions": dims}
