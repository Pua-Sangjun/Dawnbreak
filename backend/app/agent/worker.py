"""WORKER: Planner 가 준 작업 목록을 Tool 호출로 수행한다.

LLM 호출 조건 (F3021) — 아래를 모두 만족할 때만 worker_decide 를 부른다:
  ① worker_llm 이 켜져 있고
  ② 실패 코드가 FIXABLE_CODES(결과 없음·대상 없음·잘못된 입력) 이며
  ③ 작업에 고칠 수 있는 인자(free)가 있고
  ④ 같은 Tool 재시도 횟수가 WORKER_MAX_RETRIES 미만일 때
정상 경로, UPSTREAM(치명적 실패), 필수 인자 누락, 모호함(AMBIGUOUS)은 LLM 에 넘기지 않는다 (규칙으로 처리한다).

LLM 의 판단은 제안일 뿐이다: retry 는 같은 Tool·free 인자만 바꿀 수 있고(고정 인자 변경은 거부), 검증을 통과해야 반영된다.
스스로 풀지 못한 실패는 사유와 함께 Planner 에게 돌려준다 (planner.receive).
"""

import contextvars
import copy
import threading

from ..events import bus
from . import executor
from .analyzer import clean, norm
from .executor import call_tool, clarify, determine_season, pick_place, pick_show, select_episodes
from .llm import LLMError
from .runs import UnplannedTool
from .schemas import FIXABLE_CODES, WORKER_MAX_RETRIES, validate_tool_args


def _fail(task, res):
    err = res["error"]
    return {"task_failed": {"task": task["id"], "kind": task["kind"], "tool": task["tool"], "code": err["code"], "message": err["message"]}}


# ---- 작업별 수행: None(성공) 또는 {task_failed | clarification | error} ----

def _show(ctx, task, state, resolved):
    query = task["args"]["query"]
    res = call_tool(ctx, "search_candidates", {"query": query})
    if not res["ok"]:
        return _fail(task, res)
    show, options = pick_show(res["data"]["shows"], query, strict=task.get("retried", False))
    if show is None:
        labels = [{"label": f"{clean(s['title'], 60)}" + (f" ({s['premiered'][:4]})" if s.get("premiered") else ""),
                   "value": f"{clean(s['title'], 60)}" + (f" ({s['premiered'][:4]})" if s.get("premiered") else "")} for s in options]
        return clarify("show", "어떤 작품인가요? 후보 중에서 골라 주세요.", labels)
    resolved["show"] = {"id": show["show_id"], "title": clean(show["title"], 80), "image": show.get("image"), "query": state["conditions"]["show_query"]}


def _details(ctx, task, state, resolved):
    res = call_tool(ctx, "get_show_details", {"show_id": resolved["show"]["id"]})
    if not res["ok"]:
        return _fail(task, res)
    data = res["data"]
    resolved["seasons"] = [{"season": s["season"], "episode_count": s.get("episode_count")} for s in data["seasons"]]
    resolved["show"].update(image=data.get("image") or resolved["show"].get("image"), premiered=data.get("premiered"),
                            status=data.get("status"), genres=[clean(g, 30) for g in (data.get("genres") or [])][:4])


def _runtime(ctx, task, state, resolved):
    season, problem = determine_season(state["conditions"], resolved)
    if problem:
        return problem
    res = call_tool(ctx, "get_show_runtime", {"show_id": resolved["show"]["id"], "season": season})
    if not res["ok"]:
        return _fail(task, res)
    items = [{"season": e["season"], "number": e["number"], "name": clean(e["name"] or "", 120) or None, "runtime": e["runtime"]} for e in res["data"]["episodes"]]
    chosen, missing = select_episodes(items, state["conditions"].get("episodes"))
    if not chosen:
        numbers = [e["number"] for e in items if e["number"] is not None]
        span = f"{min(numbers)}~{max(numbers)}화" if numbers else "없음"
        return clarify("episodes", f"시즌 {season}에서 요청하신 회차를 찾지 못했어요. 이 시즌의 회차: {span}. 어느 회차로 계산할까요?")
    resolved["episodes"] = {"season": season, "count": len(items)}
    resolved["selected"], resolved["missing_episodes"] = chosen, missing


def _place(ctx, task, state, resolved):
    query = task["args"]["query"]
    res = call_tool(ctx, "search_places", {"query": query})
    if not res["ok"]:
        return _fail(task, res)
    place, options = pick_place(res["data"]["places"], query)
    if place is None:
        labels = [{"label": ", ".join(x for x in (clean(p["name"], 60), clean(p["region"], 40), clean(p["country"], 40)) if x),
                   "value": ", ".join(x for x in (clean(p["name"], 60), clean(p["region"], 40)) if x)} for p in options]
        return clarify("place", "같은 이름의 도시가 여러 곳 있어요. 어느 곳인가요?", labels)
    resolved["place"] = {"name": clean(place["name"], 100), "lat": place["lat"], "lon": place["lon"], "query": state["conditions"]["place_query"],
                         "region": clean(place["region"], 40), "country": clean(place["country"], 40)}


def _weather(ctx, task, state, resolved):
    """날씨는 참고 정보다. 실패해도 재계획하지 않고 판정에는 영향이 없다 (없음으로 기록만 한다)."""
    place, c = resolved["place"], state["conditions"]
    res = call_tool(ctx, "get_night_weather", {"area": place["name"], "date": c["date"], "hour": int(c["start"][:2]), "lat": place["lat"], "lon": place["lon"]})
    resolved["weather"] = {k: res["data"].get(k) for k in ("temperature_c", "precipitation_mm", "cloud_cover_pct", "condition")} if res["ok"] else None


HANDLERS = {"show": _show, "details": _details, "runtime": _runtime, "place": _place, "weather": _weather}


# ---- Worker LLM 판단 ----

def eligible(task, failure, retries, worker_llm):
    return bool(worker_llm and failure["code"] in FIXABLE_CODES and task["free"] and retries < WORKER_MAX_RETRIES)


def _decide(ctx, llm, task, failure, tried, retries):
    """LLM 에게 묻고 검증을 통과한 결정만 돌려준다. 실패·거부는 None (Planner 에게 넘긴다)."""
    view = {"tool": task["tool"], "kind": task["kind"], "tried": list(tried), "failure": failure["code"], "free": task["free"]}
    try:
        raw = llm.worker_decide(view)
    except LLMError as exc:
        ctx.recorder.worker_decision(task, "none", False, f"LLM {exc.code}")
        return None
    action = raw.get("action") if isinstance(raw, dict) else None
    reason = clean(raw.get("reason", ""), 120) if isinstance(raw, dict) else ""
    if action == "retry":
        original = str(raw.get("query") or "").strip()
        query = clean(original, 100)
        args = {"query": query}
        if not query or len(original) > 100 or norm(query) in {norm(t) for t in tried}:  # 너무 긴 값은 잘라 쓰지 않고 거부한다
            ctx.recorder.worker_decision(task, "retry", False, "같은 값이거나 비어 있음")
            return None
        if "query" not in task["free"] or validate_tool_args(task["tool"], args):
            ctx.recorder.guard("fixed_arg_change", task["tool"])  # free 가 아닌 인자를 바꾸려 했거나 입력 규격 위반
            ctx.recorder.worker_decision(task, "retry", False, "고정 인자 변경 시도 또는 규격 위반")
            return None
        ctx.recorder.worker_decision(task, "retry", True, reason, changed=["query"])
        return {"action": "retry", "args": args}
    if action == "skip" and task.get("optional"):
        ctx.recorder.worker_decision(task, "skip", True, reason)
        return {"action": "skip"}
    ctx.recorder.worker_decision(task, action if action in ("skip", "replan") else "none", action == "replan", reason or "계획 변경 요청")
    return None  # skip 은 선택 작업에서만 허용하고, 나머지는 Planner 의 재계획으로 넘긴다


def _perform(ctx, task, state, resolved, llm, worker_llm, results):
    task = copy.deepcopy(task)
    kind = task["kind"]
    tried = ctx.worker_tried.setdefault(kind, [])  # 재계획으로 작업이 다시 만들어져도 이미 시도한 검색어를 기억한다
    if "query" in task["args"] and task["args"]["query"] not in tried:
        tried.append(task["args"]["query"])
    retries = 0
    while True:
        ctx.check()
        try:
            outcome = HANDLERS[task["kind"]](ctx, task, state, resolved)
        except UnplannedTool as exc:
            results.append({"id": task["id"], "status": "failed", "code": "UNPLANNED_TOOL", "retries": retries, "decision": "blocked"})
            return {"unplanned": str(exc)}
        failure = (outcome or {}).get("task_failed")
        if outcome is None:
            results.append({"id": task["id"], "status": "ok", "code": None, "retries": retries, "decision": None})
            return None
        if failure is None:  # 되묻기·중단: LLM 에게 넘기지 않는다 (사용자에게 묻거나 멈출 일)
            results.append({"id": task["id"], "status": "needs_input" if "clarification" in outcome else "failed",
                            "code": (outcome.get("error") or {}).get("code"), "retries": retries, "decision": None})
            return outcome
        # 재시도 예산은 실행 단위로 센다: 재계획 뒤에 Planner 의 규칙 기반 검색어 변형이 실패해도 Worker LLM 이 다시 끝없이 불려 나오지 않는다
        decision = _decide(ctx, llm, task, failure, tried, ctx.worker_used[kind]) if eligible(task, failure, ctx.worker_used[kind], worker_llm) else None
        if decision and decision["action"] == "retry":
            retries += 1
            ctx.worker_used[kind] += 1
            task["args"].update(decision["args"])  # free 인자만 바뀐다. fixed 는 손대지 않는다
            task["retried"] = True
            tried.append(decision["args"]["query"])
            continue
        if decision and decision["action"] == "skip":
            results.append({"id": task["id"], "status": "skipped", "code": failure["code"], "retries": retries, "decision": "skip"})
            return None
        results.append({"id": task["id"], "status": "failed", "code": failure["code"], "retries": retries, "decision": "replan"})
        return {"unresolved": failure}


# 서로 의존하지 않는 두 작업 묶음. 작품 조회 체인(작품→시즌→회차)과 도시 조회(→날씨)는 앞선 결과를 서로 쓰지 않으므로 동시에 돌려 기다리는 시간을 줄인다.
# 각 묶음은 resolved 의 서로 다른 키만 쓰고, 묶음 안에서는 계획 순서를 지킨다.
LANES = (frozenset({"show", "details", "runtime"}), frozenset({"place", "weather"}))
PARALLEL = True  # False 면 묶음을 차례로 돌린다 (측정 스크립트가 전후를 비교할 때 쓴다)


def _lanes(tasks):
    lanes = [[t for t in tasks if t["kind"] in group] for group in LANES]
    return [lane for lane in lanes if lane]


def _run_lane(ctx, lane, state, resolved, llm, worker_llm, results):
    for task in lane:
        outcome = _perform(ctx, task, state, resolved, llm, worker_llm, results)
        if outcome:
            return outcome
    return None


def run_tasks(ctx, state, llm, worker_llm):
    """계획된 작업을 수행한다(독립인 두 묶음은 병렬). 반환: 상태 갱신 (resolved, results 와 failure/clarification/error 중 하나)."""
    resolved = copy.deepcopy(state.get("resolved", {}))
    results, updates = [], {"failure": None, "status": "ok", "anomaly": None}
    ctx.recorder.message("planner", "worker", "task_list", {"tasks": [{"id": t["id"], "tool": t["tool"], "fixed": t["fixed"], "free": t["free"]} for t in state["plan"]]})
    tasks = [t for t in state["plan"] if t.get("via") != "judge"]  # 일출 조회는 JUDGE 단계가 한다
    lanes = _lanes(tasks)
    outcomes, errors = [None] * len(lanes), [None] * len(lanes)
    if len(lanes) > 1 and PARALLEL:
        def body(i):
            try:
                outcomes[i] = _run_lane(ctx, lanes[i], state, resolved, llm, worker_llm, results)
            except BaseException as exc:  # noqa: BLE001 — 취소·시간 초과 같은 중단 신호는 아래에서 다시 던진다
                errors[i] = exc

        threads = [threading.Thread(target=contextvars.copy_context().run, args=(body, i), daemon=True) for i in range(len(lanes))]  # 이벤트가 같은 run·세션으로 기록되게 컨텍스트를 가져간다
        for th in threads:
            th.start()
        for th in threads:
            th.join()
    else:
        for i, lane in enumerate(lanes):
            try:
                outcomes[i] = _run_lane(ctx, lane, state, resolved, llm, worker_llm, results)
            except BaseException as exc:  # noqa: BLE001
                errors[i] = exc
    error = next((e for e in errors if e is not None), None)
    if error is not None:
        raise error
    order = {t["id"]: n for n, t in enumerate(tasks)}
    results.sort(key=lambda r: order.get(r["id"], 0))
    outcome = next((o for o in outcomes if o), None)  # 계획 순서가 앞선 묶음의 결과가 우선
    if outcome:
        if "unresolved" in outcome:
            updates["unresolved"] = outcome["unresolved"]
            ctx.recorder.message("worker", "planner", "replan_request", {"task": outcome["unresolved"]["task"], "code": outcome["unresolved"]["code"]})
        elif "unplanned" in outcome:
            updates["anomaly"] = {"rule": "unplanned_tool_call", "tool": outcome["unplanned"]}
        else:
            updates.update(outcome)
    ctx.recorder.message("worker", "planner", "task_results", {"results": results})
    updates["resolved"], updates["task_results"] = resolved, results
    return updates
