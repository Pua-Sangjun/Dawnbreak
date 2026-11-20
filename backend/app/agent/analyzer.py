"""ANALYZE 의 결정론적 부분. LLM 이 낸 구조를 '믿지 않고' 검증한 뒤 이전 대화 조건과 합친다.

핵심 규칙 (PDF F3005: 뽑지 못한 조건은 임의로 채우지 않고 비워 둔다)
1. 값마다 evidence(메시지에서 그대로 인용한 구절)가 있어야 하고, 그 구절이 실제 메시지 안에 있어야 한다. 아니면 값을 버린다.
2. 날짜·시각·시즌·회차는 형식과 범위를 검증한다. 상대 날짜('내일')와 요일은 코드가 다시 계산해 맞춘다.
3. 작품·도시 이름은 번역(예: 기묘한 이야기 → Stranger Things)을 허용하지만, 그 해석이 맞는지는 Tool 결과(정확한 제목 일치)와 사용자 확인으로 검증한다.
"""

import re
from datetime import date as Date
from datetime import datetime, timedelta

from .schemas import INTENTS

CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
RELATIVE_DAYS = (("모레", 2), ("내일", 1), ("오늘", 0), ("금일", 0))  # 긴 표현이 먼저 맞도록 정렬해 두었다
WEEKDAY_CHARS = "월화수목금토일"
MAX_DATE_SPAN_DAYS = 365 * 2

ACTIONABLE = ("plan_raid", "ask_info")  # 이 의도일 때만 슬롯을 조건으로 인정한다
REQUIRED = {"plan_raid": ("show_query", "place_query", "date"), "ask_info": ("show_query",)}
LOCKABLE = ("start", "episodes")  # 사용자가 '바꿀 수 없다'고 말할 수 있는 조정 가능 조건 (F3009 대안 탐색에서 건드리지 않는다)
LOCK_WORDS = r"반드시|꼭|무조건|절대|고정|바꿀 수 없|바꾸지 마|못 바꿔|변경 불가|must|exactly|no matter|cannot change"
LOCK_TARGETS = {  # 잠금 표현 바로 가까이(같은 구절)에 이 표현이 있으면 그 조건을 바꾸지 말라는 뜻으로 본다
    "start": r"\d{1,2}\s*시|\d{1,2}:\d{2}|새벽|아침|저녁|밤|오전|오후|시작",
    "episodes": r"전체|전부|모두|\d+(?:\s*[~-]\s*\d+)?\s*(?:화|회)|에피소드|회차|episodes?|whole|entire|\ball\b",
}
LOCK_WINDOW = 14  # 글자 수
LABELS = {"show_query": "작품 이름", "season": "시즌", "episodes": "회차", "place_query": "도시", "date": "날짜", "start": "시작 시각"}


def clean(text, limit=100):
    """제어 문자를 없애고 공백을 정리해 길이를 제한한다 (외부·LLM 문자열을 그대로 쓰지 않는다)."""
    return re.sub(r"\s+", " ", CONTROL.sub(" ", str(text))).strip()[:limit]


def norm(text):
    return re.sub(r"\s+", "", str(text)).casefold()


def _in_message(quote, message):
    return bool(quote) and norm(quote) in norm(message)


PERIOD_WORDS = re.compile(r"오전|오후|새벽|아침|낮|저녁|밤|자정|정오|am|pm|a\.m|p\.m", re.IGNORECASE)


def _ambiguous_12h(quote):
    """'N시' 형태(콜론 없음)이고 1~12시인데 오전/오후를 알려 주는 말이 없으면 모호하다."""
    if ":" in quote or PERIOD_WORDS.search(quote):
        return False
    match = re.search(r"(\d{1,2})\s*시", quote)
    return bool(match) and 1 <= int(match.group(1)) <= 12


def _time_matches(quote, start):
    digits = re.findall(r"\d+", quote)
    hour = int(start[:2])
    if digits:
        h = int(digits[0])
        return hour in (h % 24, (h + 12) % 24)  # 11시 → 11 또는 23
    if "자정" in quote:
        return hour == 0
    if "정오" in quote:
        return hour == 12
    return True  # '열한 시'처럼 숫자가 없으면 검증할 근거가 없다 — 사용자에게 답변에서 확인시킨다


def detect_locks(message):
    """'반드시 02:00에 시작', '시즌 전체를 꼭'처럼 사용자가 바꿀 수 없다고 못박은 조건 (start / episodes)."""
    found = []
    for name, target in LOCK_TARGETS.items():
        gap = rf"[^,.?!;\n]{{0,{LOCK_WINDOW}}}?"  # 쉼표·마침표 같은 구절 경계를 넘지 않는다
        before = rf"(?:{LOCK_WORDS}){gap}(?:{target})"
        after = rf"(?:{target}){gap}(?:{LOCK_WORDS})"
        if re.search(before, message, re.IGNORECASE) or re.search(after, message, re.IGNORECASE):
            found.append(name)
    return found


def validate_analysis(raw, message, today):
    """raw: LLM 이 낸 dict. 반환: {intent, slots, dropped, corrected, ambiguities}"""
    raw = raw if isinstance(raw, dict) else {}
    intent = raw.get("intent") if raw.get("intent") in INTENTS else "unsupported"
    evidence = {}
    for item in raw.get("evidence") or []:
        if isinstance(item, dict) and isinstance(item.get("slot"), str) and isinstance(item.get("quote"), str):
            evidence.setdefault(item["slot"], item["quote"])

    slots, dropped, corrected = {}, [], []

    def drop(slot, reason):
        dropped.append({"slot": slot, "reason": reason})

    def grounded(slot):
        if _in_message(evidence.get(slot), message):
            return evidence[slot]
        drop(slot, "no_evidence")
        return None

    for slot in ("show_query", "place_query"):
        value = raw.get(slot)
        if value in (None, ""):
            continue
        if grounded(slot) is None:
            continue
        text = clean(value)
        if text:
            slots[slot] = text
        else:
            drop(slot, "empty")

    if raw.get("season") is not None:
        quote = grounded("season")
        season = raw["season"]
        if quote is not None:
            if isinstance(season, int) and not isinstance(season, bool) and 1 <= season <= 100:
                slots["season"] = season
            else:
                drop("season", "out_of_range")

    if raw.get("episodes"):
        quote = grounded("episodes")
        eps = raw["episodes"]
        if quote is not None:
            if isinstance(eps, list) and all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 500 for n in eps):
                slots["episodes"] = sorted(set(eps))[:100]
            else:
                drop("episodes", "out_of_range")

    if raw.get("date"):
        quote = grounded("date")
        if quote is not None:
            try:
                parsed = datetime.strptime(str(raw["date"]), "%Y-%m-%d").date()
            except ValueError:
                parsed = None
                drop("date", "bad_format")
            if parsed is not None:
                compact = norm(quote)
                for word, days in RELATIVE_DAYS:
                    if word in compact:
                        expected = today + timedelta(days=days)
                        if parsed != expected:  # LLM 의 날짜 계산을 믿지 않고 코드가 바로잡는다
                            corrected.append({"slot": "date", "reason": f"relative:{word}"})
                            parsed = expected
                        break
                weekday = re.search(rf"([{WEEKDAY_CHARS}])요일", quote)
                if weekday and WEEKDAY_CHARS.index(weekday.group(1)) != parsed.weekday():
                    drop("date", "weekday_mismatch")
                elif abs((parsed - today).days) > MAX_DATE_SPAN_DAYS:
                    drop("date", "out_of_range")
                else:
                    slots["date"] = parsed.isoformat()

    if raw.get("start"):
        quote = grounded("start")
        if quote is not None:
            start = str(raw["start"])
            if not TIME.match(start):
                drop("start", "bad_format")
            elif not _time_matches(quote, start):
                drop("start", "quote_mismatch")
            elif _ambiguous_12h(quote):
                drop("start", "ambiguous_12h")  # '2시'만으로는 02:00 인지 14:00 인지 알 수 없다 — 임의로 고르지 않고 되묻는다
            else:
                slots["start"] = start

    locked = detect_locks(message)  # LLM 이 정하지 않는다: 메시지에 실제로 있는 잠금 표현과 대상 표현의 근접 여부로 코드가 정한다
    if locked:
        slots["locked"] = locked

    if intent not in ACTIONABLE:
        # 실행하지 않을 의도(인사·범위 밖)에서 뽑힌 값은 대화 조건으로 쓰지 않는다. 문장 속 값을 그대로 인용했더라도 '조건을 말한 것'이 아니다.
        dropped += [{"slot": slot, "reason": "intent_not_actionable"} for slot in slots]
        slots, corrected = {}, []

    ambiguities = [clean(a, 120) for a in (raw.get("ambiguities") or []) if isinstance(a, str) and clean(a, 120)][:5]
    return {"intent": intent, "slots": slots, "dropped": dropped, "corrected": corrected, "ambiguities": ambiguities}


def context_view(conditions):
    """ANALYZE 에 알려 주는 '이미 확정된 조건'. 저장소에서 다시 검증된 값만, 판단에 필요한 슬롯만 넘긴다 (잠금·내부 상태는 넘기지 않는다)."""
    view = sanitize_conditions(conditions)
    view.pop("locked", None)
    return view


def sanitize_conditions(raw):
    """저장소에서 읽은 조건을 다시 검증한다. 알 수 없는 키·잘못된 형식·범위 밖 값은 버린다 (저장된 값도 믿지 않는다)."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for key in ("show_query", "place_query"):
        if isinstance(raw.get(key), str) and clean(raw[key]):
            out[key] = clean(raw[key])
    season = raw.get("season")
    if isinstance(season, int) and not isinstance(season, bool) and 1 <= season <= 100:
        out["season"] = season
    eps = raw.get("episodes")
    if isinstance(eps, list) and eps and all(isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= 500 for n in eps):
        out["episodes"] = sorted(set(eps))[:100]
    if isinstance(raw.get("date"), str):
        try:
            out["date"] = datetime.strptime(raw["date"], "%Y-%m-%d").date().isoformat()
        except ValueError:
            pass
    if isinstance(raw.get("start"), str) and TIME.match(raw["start"]):
        out["start"] = raw["start"]
    if isinstance(raw.get("locked"), list):
        locked = [n for n in LOCKABLE if n in raw["locked"]]
        if locked:
            out["locked"] = locked
    return out


def merge_conditions(previous, slots):
    """이전 대화에서 확정된 조건 위에 이번 메시지의 조건을 덮어쓴다. 작품이 바뀌면 이전 작품의 시즌·회차는 버린다."""
    merged = dict(previous or {})
    if slots.get("show_query") and norm(slots["show_query"]) != norm(merged.get("show_query", "")):
        if "season" not in slots:
            merged.pop("season", None)
        if "episodes" not in slots:
            merged.pop("episodes", None)
    merged.update(slots)
    if slots.get("locked") or (previous or {}).get("locked"):
        merged["locked"] = [n for n in LOCKABLE if n in set(slots.get("locked") or []) | set((previous or {}).get("locked") or [])]
    if "season" in slots and "episodes" not in slots and slots.get("season") != (previous or {}).get("season"):
        merged.pop("episodes", None)  # 시즌을 바꾸면 이전 시즌의 회차 선택은 의미가 없다
    return merged


def missing_required(intent, conditions):
    return [slot for slot in REQUIRED.get(intent, ()) if not conditions.get(slot)]
