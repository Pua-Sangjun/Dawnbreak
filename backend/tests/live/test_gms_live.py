"""실제 GMS(LLM) 호출 테스트. 기본 실행에서는 건너뛴다: DAWNBREAK_LIVE=1 .venv/bin/python -m pytest tests/live -q

- 키·주소·모델은 backend/.env 에서만 읽고, 값은 출력하지 않는다 (실패 메시지에도 넣지 않는다).
- TVMaze·일출 등 다른 외부 API 는 녹화본(fake_http)을 쓴다. LLM 만 진짜다.
- LLM 출력은 매번 조금씩 다를 수 있어, 문장이 아니라 '검증을 통과한 구조'를 확인한다.
"""

import os
from datetime import date, timedelta
from pathlib import Path

import pytest
from dotenv import dotenv_values

from app.agent import analyzer
from app.agent.llm import GmsLLM, LLMError
from app.agent.responder import valid_explanation
from app.tools import PHOTON
from tests.conftest import RECORDED
from tests.live.cases import CASES, TODAY, check
from tests.live.recorder import observe
from tests.test_agent import chat, world

pytestmark = pytest.mark.skipif(os.getenv("DAWNBREAK_LIVE") != "1", reason="실제 GMS 호출은 DAWNBREAK_LIVE=1 일 때만")

def live_world():
    """LLM 이 도시를 사용자가 쓴 그대로('서울') 뽑아도 녹화본 Photon 이 응답하게 한다."""
    return [(lambda u, p: u == PHOTON and p.get("q") in ("서울", "Seoul"), RECORDED["photon_seoul"]), *world()]


@pytest.fixture(scope="module")
def llm():
    cfg = dotenv_values(Path(__file__).resolve().parents[2] / ".env")
    if not all(cfg.get(k) for k in ("GMS_API_KEY", "GMS_BASE_URL", "GMS_MODEL")):
        pytest.skip("backend/.env 에 GMS 설정이 없습니다")
    return GmsLLM(cfg["GMS_API_KEY"], cfg["GMS_BASE_URL"], cfg["GMS_MODEL"])


def analyze(llm, case_id):
    """LLM 원본 출력과 검증 결과를 기록하고, 기대와 다른 점을 함께 돌려준다."""
    message = CASES[case_id]["message"]
    try:
        raw = llm.analyze(message, {"today": TODAY})
    except LLMError as exc:
        observe(case=case_id, stage="llm", error=exc.code, cause=exc.cause_type)
        raise
    out = analyzer.validate_analysis(raw, message, TODAY)
    problems = check(case_id, out)
    observe(case=case_id, stage="validated", raw=raw, slots=out["slots"], dropped=out["dropped"], corrected=out["corrected"], problems=problems)
    return out, problems


@pytest.mark.parametrize("case_id", list(CASES))
def test_analysis_case(llm, case_id):
    out, problems = analyze(llm, case_id)
    assert not problems, problems


def test_end_to_end_graph_with_real_llm(llm, agent_client, fake_http):
    fake_http(*live_world())
    client = agent_client(llm)
    run = chat(client, "2026-11-20 서울에서 Stranger Things season 1 episodes 1-3 을 23:00 에 시작하면 일출 전에 끝나?", timeout=60)
    assert run["status"] == "completed", run["error"]
    assert run["result"]["card"]["verdict"] == "SUCCESS" and run["result"]["card"]["judgement"]["total_runtime_min"] == 157
    assert [s["status"] for s in run["steps"]] == ["done"] * 5


def test_followup_conversation_with_real_llm(llm, agent_client, fake_http):
    fake_http(*live_world())
    client = agent_client(llm)
    first = chat(client, "2026-11-20 서울에서 Stranger Things season 1 episodes 1-3 을 23:00 에 시작하면?", timeout=60)
    assert first["status"] == "completed"
    second = chat(client, "그럼 02:00 에 시작하면 어때?", timeout=60)
    assert second["status"] == "completed" and second["result"]["card"]["draft"]["start"] == "02:00"
    assert second["result"]["card"]["draft"]["show_id"] == 2993


def test_missing_info_end_to_end_asks_user(llm, agent_client, fake_http):
    fake_http(*live_world())
    run = chat(agent_client(llm), "Stranger Things 시즌 1 볼 건데 되나?", timeout=60)
    assert run["status"] == "needs_input" and run["tool_calls"] == []


def test_explanation_is_grounded_or_rejected(llm):
    facts = {"verdict": "SUCCESS", "show": "Stranger Things", "season": 1, "episode_count": 3, "first_episode": 1, "last_episode": 3,
             "total_runtime_min": 157, "place": "Seoul", "date": "2026-11-20", "start": "23:00", "finish": "01:37", "sunrise": "07:16",
             "buffer_min": 339, "latest_start": "04:39", "safe_start": "04:09", "caution_min": 30, "warnings": [], "weather": None}
    text = llm.explain(facts)
    assert isinstance(text, str) and text.strip()
    # 통과 여부는 보고용: 통과하면 덧붙이고 아니면 템플릿만 쓴다. 어느 쪽이든 판정은 facts 가 정한다.
    print("explanation accepted:", valid_explanation(text, facts))


# ---- 후속 질문 (Phase 8.2): 이전 확정 조건과 함께 ANALYZE 하고, 바뀐 조건만 받아들인다 ----
PREVIOUS = {"show_query": "Stranger Things", "season": 1, "episodes": [1, 2, 3], "place_query": "Seoul", "date": "2026-11-20", "start": "23:00"}
FOLLOWUP_REPS = int(os.getenv("DAWNBREAK_FOLLOWUP_REPS", "5"))


def _only_start(out):
    return [] if out["intent"] == "plan_raid" and out["slots"] == {"start": "02:00"} else [f"기대 plan_raid + start 02:00 만, 실제 {out['intent']} {out['slots']}"]


def _standalone(out):
    """이전 조건이 없으면 '컨텍스트 부족'이어야 한다: unsupported 로 버리지 않고(plan_raid), 작품·도시·날짜를 지어내지 않는다 (시작 시각은 뽑아도 안 뽑아도 같은 되묻기가 된다)."""
    invented = [s for s in ("show_query", "place_query", "date") if s in out["slots"]]
    return [] if out["intent"] == "plan_raid" and not invented and out["slots"].get("start") in (None, "02:00") else [f"기대 plan_raid + 지어낸 조건 없음, 실제 {out['intent']} {out['slots']}"]


def _unsupported(out):
    return [] if out["intent"] == "unsupported" and out["slots"] == {} else [f"기대 unsupported + 슬롯 없음, 실제 {out['intent']} {out['slots']}"]


def _ambiguous(out):
    return [] if "start" not in out["slots"] and (out["intent"] != "plan_raid" or any(d["reason"] == "ambiguous_12h" for d in out["dropped"])) else [f"모호한 시각을 확정함: {out['slots']} {out['dropped']}"]


def _switch(out):
    dark = "dark" in str(out["slots"].get("show_query", "")).lower()
    merged = analyzer.merge_conditions(PREVIOUS, out["slots"])
    return [] if out["intent"] == "plan_raid" and dark and "episodes" not in merged and "season" not in merged else [f"작품 전환 실패: {out['intent']} {out['slots']} → {merged}"]


FOLLOWUPS = {
    "standalone_time": ("02:00에 시작하면 어때?", {}, _standalone),
    "time_change_with_context": ("그럼 02:00에 시작하면 어때?", PREVIOUS, _only_start),
    "unsupported_with_time": ("02:00에 시작하는 영화 추천해 줘", PREVIOUS, _unsupported),
    "ambiguous_time": ("그럼 2시에 시작하면 어때?", PREVIOUS, _ambiguous),
    "switch_show": ("그럼 Dark 로 바꿔서 해볼래", PREVIOUS, _switch),
}


@pytest.mark.parametrize("case_id", list(FOLLOWUPS))
def test_followup_analysis_with_context_repeated(llm, case_id):
    """같은 후속 질문을 여러 번 보내 모든 시도를 기록한다. 하나라도 실패하면 테스트는 실패하고, 실패한 시도와 재시도 결과가 모두 JSONL 에 남는다."""
    message, previous, check_fn = FOLLOWUPS[case_id]
    failures = []
    for attempt in range(1, FOLLOWUP_REPS + 1):
        try:
            raw = llm.analyze(message, {"today": TODAY, "previous": previous})
        except LLMError as exc:
            observe(case=f"followup:{case_id}", stage="llm", attempt=attempt, error=exc.code, cause=exc.cause_type)
            failures.append((attempt, f"LLM {exc.code}"))
            continue
        out = analyzer.validate_analysis(raw, message, TODAY)
        problems = check_fn(out)
        observe(case=f"followup:{case_id}", stage="validated", attempt=attempt, intent=out["intent"], slots=out["slots"], dropped=out["dropped"], problems=problems)
        if problems:
            failures.append((attempt, problems))
    assert not failures, f"{len(failures)}/{FOLLOWUP_REPS} 실패: {failures}"


# ---- Phase 8.3: 후속 질문 대화 사슬의 불필요한 되묻기 빈도 (재시도 없음, 모든 시도 기록) ----
CHAIN_REPS = int(os.getenv("DAWNBREAK_CHAIN_REPS", "10"))
CHAIN = [  # (이름, 메시지, 기대 상태). 되묻기가 '기대'인 턴은 정상적인 되묻기다
    ("full", "2026-11-20 서울에서 Stranger Things 시즌 1 전체를 새벽 2시에 시작하면 일출 전에 끝나?", "completed"),
    ("time_change", "그럼 01:00에 시작하면 어때?", "completed"),
    ("ambiguous_time", "그럼 2시에 시작하면 어때?", "needs_input"),
    ("unsupported_with_time", "02:00에 시작하는 영화 추천해 줘", "completed"),   # 안내(info) 응답으로 끝나며 조건은 바뀌지 않는다
]


def test_followup_chain_clarification_rate_with_real_llm(llm, agent_client, fake_http):
    """같은 대화 사슬을 CHAIN_REPS 번 돌려 되묻기(needs_input)를 '기대한 것'과 '불필요한 것'으로 나눠 센다.
    불필요한 되묻기는 실패로 취급해 재시도하지 않고 그대로 기록한다. 조건 오염(비지원 요청이 조건을 바꿈)이나 오류 종료는 테스트 실패다."""
    stats = {"unneeded_clarify": 0, "error": 0, "contaminated": 0, "ambiguity_not_asked": 0, "turns": 0}
    for rep in range(1, CHAIN_REPS + 1):
        fake_http(*live_world())
        client = _fresh_client(agent_client, llm)
        before = None
        for name, message, expected in CHAIN:
            run = chat(client, message, timeout=90)
            stats["turns"] += 1
            ctx = client.get("/api/chat/history").json()["context"]
            card = (run.get("result") or {}).get("card") or {}
            outcome = "unneeded_clarify" if run["status"] == "needs_input" and expected == "completed" else "error" if run["status"] not in ("completed", "needs_input") else "ok"
            if name == "unsupported_with_time" and before is not None and ctx.get("start") != before.get("start"):
                outcome = "contaminated"
            if name == "ambiguous_time" and run["status"] != "needs_input":
                outcome = "ambiguity_not_asked"
            if outcome in stats:
                stats[outcome] += 1
            observe(case=f"chain:{name}", stage="e2e", attempt=rep, status=run["status"], expected=expected, outcome=outcome, missing=card.get("missing"), start=ctx.get("start"))
            before = ctx
    print("chain stats:", stats)
    assert stats["error"] == 0 and stats["contaminated"] == 0 and stats["ambiguity_not_asked"] == 0, stats


def _fresh_client(agent_client, llm):
    return agent_client(llm)
