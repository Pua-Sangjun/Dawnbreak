"""EXECUTE 와 JUDGE.

- 모든 Tool 호출은 call_tool 한 곳을 거친다: 허용 목록 → 입력 검증 → 결과 재사용 → 반복·예산 한도 → 실제 호출(run_tool).
  run_tool 은 기존 Tool 레지스트리이고, 예외 없이 ok/error 로 돌아오며 tool.call·tool.result 이벤트를 남긴다.
- JUDGE 는 기존 analysis.analyze(→ judge.py)를 그대로 부른다. 판정 계산은 이 파일에도 LLM 에도 없다.
- 외부 데이터(작품·에피소드 제목 등)는 clean() 으로 정리해서만 상태에 넣는다. Tool 결과는 '데이터'이지 지시가 아니다.
"""

import copy
import hashlib
from datetime import datetime, time as clock_time
import json
import re
import time
from math import asin, cos, radians, sin, sqrt

from pydantic import ValidationError
from zoneinfo import ZoneInfo

from .. import schemas as api
from ..analysis import analyze
from ..judge import judge
from ..tools import fail, ok, run_tool
from .analyzer import clean, norm
from .runs import ToolBudgetExceeded, UnplannedTool
from .schemas import MAX_REPLANS, validate_tool_args


# ---------- 결과 모양 (노드가 상태에 더하는 갱신) ----------

def clarify(kind, question, options=None, missing=None):
    return {"status": "needs_input", "clarification": {"kind": kind, "question": question, "options": options or [], "missing": missing or []}}


def failed(code, message):
    return {"error": {"code": code, "message": message}}


def recoverable(kind, tool, code):
    return {"failure": {"kind": kind, "tool": tool, "code": code}}


# ---------- Tool 호출 관문 ----------

def call_tool(ctx, tool, args):
    if tool not in ctx.allowed:
        ctx.recorder.guard("unplanned_tool", tool)
        raise UnplannedTool(tool)  # 계획에 없는 Tool 은 실행하지 않는다
    problem = validate_tool_args(tool, args)
    if problem:
        ctx.recorder.guard("bad_args", tool)
        return fail("BAD_ARGUMENT", problem)
    key = (tool, json.dumps(args, sort_keys=True, default=str))
    hit = ctx.cache.get(key)
    if hit is not None:  # 이미 성공한 같은 호출은 다시 부르지 않는다
        ctx.recorder.tool(tool, hit, 0, reused=True)
        return hit
    with ctx.lock:  # 병렬 작업 묶음이 같은 카운터를 쓰므로 확인과 증가를 한 번에
        ctx.attempts[key] += 1
        over_repeat = ctx.attempts[key] > 1 + MAX_REPLANS  # 같은 Tool·같은 입력을 계획 횟수보다 더 부르려는 시도
        over_budget = not over_repeat and ctx.tool_calls >= ctx.tool_budget
        if not over_repeat and not over_budget:
            ctx.check()
            ctx.tool_calls += 1
    if over_repeat:
        ctx.recorder.guard("duplicate_call", tool)
        raise ToolBudgetExceeded("duplicate")
    if over_budget:
        ctx.recorder.guard("tool_budget", tool)
        raise ToolBudgetExceeded()
    ctx.recorder.tool_start(tool)
    started = time.perf_counter()
    result = run_tool(tool, **args)
    ctx.recorder.tool(tool, result, round((time.perf_counter() - started) * 1000))
    if result["ok"]:
        ctx.cache[key] = result  # 실패는 저장하지 않는다 (일시적 오류는 다시 시도할 수 있어야 한다)
    return result


# ---------- 선택 규칙: 모호하면 임의로 정하지 않고 되묻는다 ----------

def _km(a, b):
    lon1, lat1 = a
    lon2, lat2 = b
    dlon, dlat = radians(lon2 - lon1), radians(lat2 - lat1)
    x = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * 6371 * asin(sqrt(x))


def _year(query):
    found = re.search(r"\((\d{4})\)", query)
    return int(found.group(1)) if found else None


def query_variants(query):
    """NO_RESULT 재계획에서 순서대로 시도할 검색어: 원문 → 괄호·시즌 표현 제거 → 앞 두 단어."""
    base = clean(query)
    stripped = re.sub(r"\(\d{4}\)", " ", base)
    stripped = re.sub(r"\s*(시즌|season|s)\s*\d+.*$", "", stripped, flags=re.I)
    stripped = re.sub(r"\s+", " ", stripped).strip(" .,!?:;-\"'")
    words = stripped.split()
    variants, seen = [], set()
    for candidate in (base, stripped, " ".join(words[:2]) if len(words) > 2 else ""):
        if candidate and norm(candidate) not in seen:
            seen.add(norm(candidate))
            variants.append(candidate)
    return variants or [base]


def pick_show(shows, query, strict=False):
    """제목이 정확히 하나로 맞을 때만 확정한다. 아니면 (None, 후보).

    strict: Worker 의 LLM 이 검색어를 고친 경우. 결과가 하나뿐이어도 제목이 정확히 맞지 않으면 확정하지 않고 사용자에게 묻는다.
    """
    year = _year(query)
    title = norm(re.sub(r"\(\d{4}\)", "", query))
    exact = [s for s in shows if norm(s["title"]) == title]
    if year:
        exact = [s for s in exact if str(s.get("premiered") or "").startswith(str(year))]
    if len(exact) == 1:
        return exact[0], []
    if len(shows) == 1 and not exact and not strict:
        return shows[0], []
    return None, shows[:3]


def pick_place(places, query):
    """도시(city/town)를 우선하고, 같은 이름이 멀리 떨어져 여럿이면 모호한 것으로 본다 (geocode 와 같은 규칙)."""
    pool = [p for p in places if p["kind"] in ("city", "town")] or list(places)
    narrowed = [p for p in pool if p["region"] and norm(p["region"]) in norm(query)]  # '..., Illinois' 처럼 지역을 말했다면 좁힌다
    pool = narrowed or pool
    if not pool:
        return None, []
    top = pool[0]
    rivals = [p for p in pool[1:] if norm(p["name"]) == norm(top["name"]) and _km((top["lon"], top["lat"]), (p["lon"], p["lat"])) > 80]
    return (None, pool[:3]) if rivals else (top, [])


def select_episodes(items, wanted):
    if not wanted:
        return list(items), []
    by_number = {e["number"]: e for e in items if e["number"] is not None}
    chosen = [by_number[n] for n in sorted(set(wanted)) if n in by_number]
    return chosen, [n for n in sorted(set(wanted)) if n not in by_number]


def determine_season(cond, resolved):
    nums = [s["season"] for s in resolved["seasons"]]
    options = [{"label": f"시즌 {s['season']} ({s['episode_count']}화)" if s.get("episode_count") else f"시즌 {s['season']}", "value": f"시즌 {s['season']}"} for s in resolved["seasons"]]
    wanted = cond.get("season")
    if wanted is not None:
        if wanted in nums:
            return wanted, None
        return None, clarify("season", f"시즌 {wanted}은(는) 없습니다. 어느 시즌으로 계산할까요?", options)
    if len(nums) == 1:
        return nums[0], None
    if not nums:
        return None, failed("NO_RESULT", "이 작품은 시즌 정보가 없어 계산할 수 없습니다.")
    return None, clarify("season", "몇 시즌으로 계산할까요?", options)


def check_schedule(ctx, state):
    """판정 뒤에 그 시청 구간(시작~종료)이 이미 잡힌 일정과 겹치는지 본다 (F3023). 결과는 일출 판정과 함께 종합 적합성에 반영한다.

    조회에 실패하면 '겹침 없음'이 아니라 '확인하지 못함'(checked=False)으로 남긴다.
    """
    j = state["judgement"]
    if not j.get("start_at") or not j.get("finish_at"):
        return None
    tz = j["place"]["tz"]
    start, finish = datetime.fromisoformat(j["start_at"]), datetime.fromisoformat(j["finish_at"])
    days = sorted({j["start_at"][:10], j["finish_at"][:10]})  # 자정을 넘기면 이틀을 본다
    found = {}
    for day in days:
        res = call_tool(ctx, "get_free_busy", {"date": day, "tz": tz})
        if not res["ok"]:
            return {"checked": False, "reason": res["error"]["code"], "conflicts": []}
        for event in res["data"]["busy"]:
            if datetime.fromisoformat(event["start"]) < finish and datetime.fromisoformat(event["end"]) > start:
                found[(event["start"], event["end"], event["summary"])] = {"summary": clean(event["summary"], 80), "start": event["start"], "end": event["end"]}
    return {"checked": True, "reason": None, "conflicts": list(found.values())}


def _hash(judgement):
    return hashlib.sha1(json.dumps(judgement, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def run_judge(ctx, state):
    r, c = state["resolved"], state["conditions"]
    try:
        request = api.JudgeRequest(
            episodes=[api.EpisodeIn(season=e["season"], number=e["number"], name=e["name"], runtime=e["runtime"]) for e in r["selected"]],
            area=r["place"]["name"], lat=r["place"]["lat"], lon=r["place"]["lon"], date=c["date"], start=c.get("start"))
    except (ValidationError, KeyError):
        return failed("BAD_ARGUMENT", "입력 조건을 확인해 주세요.")
    if "get_dawn" not in ctx.allowed:
        ctx.recorder.guard("unplanned_tool", "get_dawn")
        raise UnplannedTool("get_dawn")
    if ctx.tool_calls >= ctx.tool_budget:
        ctx.recorder.guard("tool_budget", "get_dawn")
        raise ToolBudgetExceeded()
    ctx.check()
    ctx.tool_calls += 1
    ctx.recorder.tool_start("get_dawn")
    started = time.perf_counter()
    result = analyze(request)  # 기존 판정 경로 그대로: get_dawn(일출) + judge.py
    ctx.recorder.tool("get_dawn", result, round((time.perf_counter() - started) * 1000))
    if result["ok"]:
        return {"judgement": copy.deepcopy(result["data"]), "judgement_hash": _hash(result["data"])}
    code, message = result["error"]["code"], result["error"]["message"]
    if code == "UPSTREAM":
        return recoverable("judge", "get_dawn", code)
    return failed(code, message)


def rejudge_same_dawn(ctx, state, original):
    """시작 시각·날짜·도시가 원안과 같은 후보(회차만 다른 대안)는 일출 결과가 같으므로 get_dawn 을 다시 부르지 않고 원안 결과를 재사용해 judge.py 로 다시 판정한다."""
    tz = ZoneInfo(original["place"]["tz"])
    sunrise = datetime.fromisoformat(original["sunrise_at"])
    start = datetime.fromisoformat(original["start_at"]).astimezone(tz)
    if state["conditions"].get("start"):  # 시작 시각이 다른 후보: 원안과 같은 날짜의 그 시각 (일출 기준이 같을 때만 호출된다)
        hh, mm = map(int, state["conditions"]["start"].split(":"))
        start = datetime.combine(start.date(), clock_time(hh, mm), tz)
    chosen = [{k: e[k] for k in ("season", "number", "name", "runtime")} for e in state["resolved"]["selected"]]
    judged = judge(chosen, sunrise, start, tz=tz)
    if not judged["ok"]:
        return failed(judged["error"]["code"], judged["error"]["message"])
    warnings = [w for w in original.get("warnings", []) if w != "EPISODES_EXCLUDED"] + (["EPISODES_EXCLUDED"] if judged["data"]["excluded"] else [])
    result = {**judged["data"], "place": original["place"], "start_provided": True, "warnings": warnings, "sources": original.get("sources", [])}
    ctx.recorder.tool("get_dawn", ok(result), 0, reused=True)
    return {"judgement": copy.deepcopy(result), "judgement_hash": _hash(result)}


def judgement_intact(state):
    """판정 결과가 JUDGE 이후 바뀌지 않았는지 확인한다 (LLM·응답 단계가 판정을 바꿀 수 없다)."""
    return state.get("judgement") is not None and _hash(state["judgement"]) == state.get("judgement_hash")
