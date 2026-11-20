"""RESPOND: 답변 만들기. 본문은 항상 '실제 Tool 결과'로 채운 템플릿이다 (작품·회차·러닝타임·일출을 지어낼 수 없다).

LLM 설명은 선택 사항이다. 템플릿 본문 아래에 덧붙이며, 검증을 통과하지 못하면 버린다:
- 설명에 나온 숫자는 모두 FACTS 안에 있던 숫자여야 한다 (판정·시각·분 단위를 바꾸거나 새로 만들 수 없다).
- 링크·코드 블록이 있거나 600자를 넘으면 버린다. 판정과 반대되는 용어가 있어도 버린다.
"""

import re

from .alternatives import LABELS as ALT_LABELS
from .alternatives import REASON_TEXT
from .analyzer import LABELS, clean
from .llm import LLMError

VERDICT_TERM = {"SUCCESS": "Raid Cleared", "CAUTION": "Raid Cleared (여유 적음)", "FAILED": "Sunrise Breach"}
OPPOSITE = {"SUCCESS": ("Sunrise Breach", "실패", "불가능", "넘어"), "CAUTION": ("Sunrise Breach", "불가능"), "FAILED": ("Raid Cleared", "성공", "충분")}
WARNING_TEXT = {"DAYTIME_START": "시작 시각이 낮 시간대예요. 입력한 시각이 맞는지 확인해 주세요.",
                "START_AMBIGUOUS": "서머타임 전환으로 그 시각이 모호해요. 첫 번째 시각으로 계산했어요.",
                "EPISODES_EXCLUDED": "러닝타임이 없는 회차는 계산에서 제외했어요."}
ERROR_TEXT = {
    "NOT_CONFIGURED": "Commander Console 이 아직 설정되지 않았어요. Raid Setup 에서는 평소처럼 계산할 수 있어요.",
    "TIMEOUT": "응답이 너무 오래 걸려 중단했어요. 잠시 후 다시 시도해 주세요.",
    "FAILED": "대화 분석을 처리하지 못했어요. 잠시 후 다시 시도해 주세요. Raid Setup 에서는 평소처럼 계산할 수 있어요.",
    "BAD_OUTPUT": "대화 분석 결과가 올바르지 않았어요. 한 번 더 시도해 주세요.",
    "REPLAN_LIMIT": "외부 정보를 가져오지 못해 여러 번 다시 시도했지만 끝내 실패했어요. 잠시 후 다시 시도해 주세요.",
    "TOOL_BUDGET": "한 번에 처리할 수 있는 조회 횟수를 넘어 중단했어요. 조건을 나눠서 다시 요청해 주세요.",
    "UNPLANNED_TOOL": "계획에 없는 조회가 감지되어 안전하게 중단했어요.",
    "CANCELLED": "요청을 취소했어요.",
}
GENERIC_ERROR = "요청을 처리하지 못했어요. 잠시 후 다시 시도해 주세요."
HELP = "저는 Commander 의 Raid 를 도와요. 예) “내일 서울에서 기묘한 이야기 시즌 1 전체를 밤 11시에 시작하면 일출 전에 끝날까?” 작품·도시·날짜를 알려 주세요."
SCOPE = "저는 TV 에피소드 정주행이 일출 전에 끝나는지 계산하는 일만 도와요. 작품·도시·날짜를 알려 주시면 Raid Analysis 를 해 드릴게요."


def hhmm(iso):
    return iso[11:16] if iso else "-"


def duration(minutes):
    h, m = divmod(int(minutes), 60)
    return f"{h}시간 {m}분" if h else f"{m}분"


def error_text(code):
    return ERROR_TEXT.get(code, GENERIC_ERROR)


AMBIGUOUS_START = "시작 시각이 오전인지 오후인지 알 수 없어요. '오전 2시', '오후 2시' 또는 '02:00'처럼 알려 주세요."


def missing_text(missing):
    names = [LABELS[s] for s in missing]
    return f"{', '.join(names)}을(를) 알려 주세요."


def raid_facts(state):
    r, c, j = state["resolved"], state["conditions"], state["judgement"]
    selected = r["selected"]
    return {
        "verdict": j["verdict"], "show": r["show"]["title"], "season": r["episodes"]["season"],
        "episode_count": j["episode_count"], "first_episode": selected[0]["number"], "last_episode": selected[-1]["number"],
        "total_runtime_min": j["total_runtime_min"], "place": j["place"]["resolved_name"] or r["place"]["name"], "date": c["date"],
        "start": hhmm(j["start_at"]) if j["start_at"] else None, "finish": hhmm(j["finish_at"]) if j["finish_at"] else None,
        "sunrise": hhmm(j["sunrise_at"]), "buffer_min": j["buffer_min"], "latest_start": hhmm(j["latest_start_at"]),
        "safe_start": hhmm(j["safe_start_at"]), "caution_min": j["caution_min"], "warnings": j["warnings"], "weather": r.get("weather"),
    }


def raid_text(f):
    scope = f"{f['show']} 시즌 {f['season']} {f['episode_count']}편({duration(f['total_runtime_min'])})"
    place = f"{f['place']}, {f['date']}"
    if f["verdict"] is None:  # 시작 시각이 없으면 판정 대신 역산만 한다
        return (f"{scope}을 {place} 일출({f['sunrise']}) 전에 끝내려면 늦어도 {f['latest_start']}에는 시작해야 해요. "
                f"여유 {f['caution_min']}분을 두려면 {f['safe_start']}까지 시작하세요. 시작 시각을 알려 주시면 판정해 드릴게요.")
    head = f"{scope}을 {place} {f['start']}에 시작하면 {f['finish']}에 끝나요. 일출은 {f['sunrise']}예요."
    if f["verdict"] == "FAILED":
        tail = f"일출보다 {abs(f['buffer_min'])}분 늦어요. {VERDICT_TERM['FAILED']}. 늦어도 {f['latest_start']}에는 시작해야 해요."
    elif f["verdict"] == "CAUTION":
        tail = f"일출까지 {f['buffer_min']}분만 남아요. 여유가 적어요 ({f['caution_min']}분 미만)."
    else:
        tail = f"일출까지 {f['buffer_min']}분 여유가 있어요. {VERDICT_TERM['SUCCESS']}."
    return f"{head} {tail}"


def suitability(state):
    dawn_verdict = state["judgement"]["verdict"]
    schedule = state.get("schedule")
    if dawn_verdict == "FAILED" or (schedule and schedule["conflicts"]):
        return "FAILED"
    if dawn_verdict is None or not schedule or not schedule["checked"]:
        return None
    return dawn_verdict


def extras(f, state):
    notes = [WARNING_TEXT[w] for w in f["warnings"] if w in WARNING_TEXT and w != "EPISODES_EXCLUDED"]
    excluded = state["judgement"].get("excluded") or []
    if excluded:  # 제외한 회차와 그 사유를 번호로 밝힌다 (값을 지어내지 않고 제외했다는 사실을 그대로 말한다)
        numbers = ", ".join(f"{e['number']}화" if e.get("number") is not None else "번호 없는 회차" for e in excluded)
        notes.append(f"{numbers}는 러닝타임 정보가 없어 계산에서 제외했어요.")
    missing = state["resolved"].get("missing_episodes") or []
    if missing:
        notes.append(f"{', '.join(map(str, missing))}화는 이 시즌에 없어서 제외했어요.")
    schedule = state.get("schedule")
    if schedule and schedule["checked"] and schedule["conflicts"]:
        c = schedule["conflicts"][0]
        notes.append(f"이미 등록된 일정과 시간이 겹쳐요: {c['summary']} ({hhmm(c['start'])}~{hhmm(c['end'])}). 일출 전에 끝나더라도 이 시간대는 정주행 계획에 적합하지 않아요.")
    elif schedule and not schedule["checked"]:
        notes.append("저장된 일정과 겹치는지 확인하지 못했어요. 일정까지 포함한 적합성은 확정할 수 없어요.")
    w = f["weather"]
    if w and w.get("temperature_c") is not None:
        notes.append(f"참고로 시작 시각 날씨는 {w.get('condition') or '정보 없음'}, {w['temperature_c']}°C예요 (판정에는 반영하지 않아요).")
    return notes


def _alt_detail(item, original_start):
    j = item["judgement"]
    verdict = VERDICT_TERM.get(j["verdict"], j["verdict"])
    tail = f"{hhmm(j['finish_at'])} 종료, 일출({hhmm(j['sunrise_at'])})까지 {j['buffer_min']}분 ({verdict})"
    ch = item["changes"]
    if "start" in ch:
        return f"{ch['start']} 시작 → {tail}"
    nums = ch["episodes"]
    span = f"{nums[0]}~{nums[-1]}화" if len(nums) > 1 else f"{nums[0]}화"
    return f"{span}({j['episode_count']}편, {duration(j['total_runtime_min'])}), {original_start} 시작 → {tail}"


def alternative_lines(state):
    """제약 불충족일 때만: 원안은 그대로 두고, 대안 후보(재판정 결과 포함)나 대안을 찾지 못한 이유를 말한다 (F3009)."""
    alt = state.get("alternatives")
    if not state.get("constraint") and not alt:
        return []
    if alt and alt.get("blocked"):
        return [f"제약(일출 전에 끝나기)을 만족하지 못했어요. {REASON_TEXT.get(alt['blocked'], '대안을 탐색하지 못했어요')}."]
    items = (alt or {}).get("items") or []
    start0 = hhmm(state["judgement"]["start_at"])
    if not items:
        reasons = [f"{ALT_LABELS[d['kind']]}: {REASON_TEXT[d['reason']]}" for d in (alt or {}).get("dimensions", []) if d.get("reason")]
        return ["제약(일출 전에 끝나기)을 만족하지 못해 대안을 찾아봤지만 맞는 대안이 없었어요. " + " / ".join(reasons) + ".", "원안은 바뀌지 않았어요."]
    lines = ["제약(일출 전에 끝나기)을 만족하지 못해 대안을 찾아봤어요. 원안은 바뀌지 않았고, 아래는 같은 규칙으로 다시 판정한 대안이에요."]
    for letter, item in zip("ABCD", items):
        lines.append(f"대안 {letter} — {ALT_LABELS[item['kind']]}({item['label']}): {_alt_detail(item, start0)}.")
    lines.append("마음에 드는 대안을 누르거나 말씀해 주시면 그 조건으로 다시 계산해 드려요.")
    return lines


def show_info_text(state):
    r = state["resolved"]
    s = r["show"]
    counts = ", ".join(f"시즌 {x['season']}" + (f" {x['episode_count']}화" if x.get("episode_count") else "") for x in r["seasons"][:12])
    bits = [f"{s['title']}" + (f"({s['premiered'][:4]})" if s.get("premiered") else ""), f"시즌 {len(r['seasons'])}개: {counts}" if counts else "시즌 정보가 없어요"]
    if s.get("status"):
        bits.append(f"상태 {s['status']}")
    return "Intel Database 에서 찾은 정보예요. " + " · ".join(bits) + ". 정주행 계산은 도시와 날짜를 알려 주세요."


def _numbers(text):
    return {int(n) for n in re.findall(r"\d+", text)}


def valid_explanation(text, facts):
    if not text or len(text) > 400 or re.search(r"https?://|www\.|```|\||SUCCESS|CAUTION|FAILED", text):
        return False
    allowed = _numbers(str(facts))
    if not _numbers(text) <= allowed:
        return False
    return not any(word in text for word in OPPOSITE.get(facts.get("verdict"), ()))


def explanation(llm, facts):
    """LLM 설명. 실패·검증 실패는 None (템플릿만 쓴다)."""
    try:
        text = llm.explain(facts).strip()
    except LLMError:
        return None
    return clean(text, 600) if valid_explanation(text, facts) else None  # 길이는 자르기 전에 검사한다


def card(state, facts):
    r, j = state["resolved"], state["judgement"]
    return {"type": "verdict", "verdict": j["verdict"], "title": f"{r['show']['title']} · 시즌 {r['episodes']['season']}", "image": r["show"].get("image"),
            "episodes": [e["number"] for e in r["selected"]], "date": state["conditions"]["date"], "start": state["conditions"].get("start"),
            "judgement": j, "suitability": suitability(state), "weather": r.get("weather"), "draft": draft(state), "schedule": state.get("schedule"),
            "constraint": state.get("constraint"), "alternatives": state.get("alternatives")}


def draft(state):
    """Raid Setup 에서 이어서 작성할 수 있는 값 (시작 시각이 없으면 이어 쓰기를 제공하지 않는다)."""
    r, c = state["resolved"], state["conditions"]
    if not c.get("start"):
        return None
    return {"show_id": r["show"]["id"], "title": r["show"]["title"], "season": r["episodes"]["season"], "episodes": [e["number"] for e in r["selected"]],
            "area": r["place"]["name"], "lat": r["place"]["lat"], "lon": r["place"]["lon"], "date": c["date"], "start": c["start"]}
