"""대표 시나리오 검증 + F3021 비교 (실제 GMS · 실제 외부 API · 임시 DB).

    .venv/bin/python -m scripts.verify_scenarios [--reps 3] [--only 이름 ...]

- 키·주소·모델은 backend/.env 에서만 읽고 출력하지 않는다. 개발 DB 는 건드리지 않고 임시 DB 를 쓴다.
- '장애 주입'(inject) 시나리오는 실제 외부 API 앞에 실패를 끼워 넣는다 (재계획·상한·Tool 실패를 만들기 위해). 보고서에 그렇게 표시한다.
- 출력: reports/scenarios/results.json (실행 결과·로그 요약·시간), log-sample-*.json (이벤트 전체, 비밀정보·메시지 원문 없음)
- 비교(F3021): 같은 시나리오를 A(Worker LLM 끔 · 검증 끔 = Phase 7 구조)와 B(둘 다 켬 = Phase 8 구조)로 reps 번씩 돌려 재계획 수·LLM 호출 수·응답 시간을 모은다.
"""

import argparse
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("DAWNBREAK_DB", ":memory:")  # app.main 이 import 때 기본 DB 로 앱을 만든다 → 개발 DB 를 건드리지 않게 먼저 막는다 (fault_server 는 DB 를 직접 지정)

from dotenv import dotenv_values
from fastapi.testclient import TestClient

from app import http_client
from app.agent.llm import GmsLLM, UnavailableLLM
from app.events import bus
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "scenarios"
TERMINAL = ("completed", "needs_input", "failed", "cancelled", "timeout")
SHOW = "내일 서울에서 Stranger Things 시즌 1 전체를 밤 11시에 시작하면 일출 전에 끝날까?"


class FaultyHttp:
    """실제 HTTP 클라이언트 앞에서 일부 호출을 실패시킨다. rules: [{match(url), times(None=항상), status}]"""

    def __init__(self, inner, rules):
        self.inner, self.rules = inner, [dict(r) for r in rules]

    def get_json(self, url, params=None):
        for rule in self.rules:
            if rule["match"](url) and (rule["times"] is None or rule["times"] > 0):
                if rule["times"] is not None:
                    rule["times"] -= 1
                return {"_status": rule["status"]}
        return self.inner.get_json(url, params)


search_fail = lambda times: [{"match": lambda u: "api.tvmaze.com/search/shows" in u, "times": times, "status": 599}]
weather_fail = [{"match": lambda u: "api.open-meteo.com" in u, "times": None, "status": 500}]

# name: (메시지 목록, 장애 주입 규칙, 기대) — 기대는 검증 가능한 것만 적는다
SCENARIOS = {
    "one_shot": {"kind": "한 번에 충족", "messages": [SHOW], "faults": [], "expect": {"status": "completed", "verdict": "SUCCESS", "replans": 0}},
    "replan_upstream": {"kind": "재계획 필요 (장애 주입: TVMaze 검색 1회 실패)", "messages": [SHOW], "faults": search_fail(1), "expect": {"status": "completed", "verdict": "SUCCESS", "replans": 1}},
    "replan_limit": {"kind": "상한 도달 (장애 주입: TVMaze 검색 항상 실패)", "messages": [SHOW], "faults": search_fail(None), "expect": {"status": "failed", "error": "REPLAN_LIMIT", "replans": 3}},
    "tool_failure": {"kind": "Tool 하나 실패 (장애 주입: Open-Meteo 항상 실패) + 이어서 다른 요청", "messages": [SHOW, "그럼 새벽 2시에 시작하면?"], "faults": weather_fail,
                     "expect": {"status": "completed", "verdict": "SUCCESS", "replans": 0}},
    "no_tool": {"kind": "Tool 불필요", "messages": ["안녕하세요! 뭘 할 수 있어요?"], "faults": [], "expect": {"status": "completed", "tools": 0}},
    # 대조군: 한글 제목이어도 ANALYZE 의 LLM 이 영문 원제로 정규화하고 TVMaze 도 별칭을 풀어 주므로, 첫 검색이 성공한다 (Worker LLM 이 필요 없다)
    "korean_title": {"kind": "한글 제목 (대조군: 첫 검색 성공)", "messages": ["내일 서울에서 기묘한 이야기 시즌 1 전체를 밤 11시에 시작하면 일출 전에 끝날까?"], "faults": [], "expect": {"status": "completed", "verdict": "SUCCESS"}},
    # 실제 TVMaze 가 첫 검색에서 NO_RESULT 를 내는 요청 (탐색으로 확인한 것). Worker LLM 이 켜져 있으면 영문 원제로 고쳐 같은 Tool 을 다시 부른다
    "native_title_no_result": {"kind": "결과 없음 → Worker 인자 수정 (실제 NO_RESULT)", "messages": ["내일 서울에서 스타트렉 더 넥스트 제너레이션 시즌 1 1~3화를 밤 11시에 시작하면 일출 전에 끝날까?"], "faults": [], "expect": {"status": "completed"}},
    "noisy_title_no_result": {"kind": "결과 없음 → Worker 인자 수정 (군더더기가 붙은 제목)", "messages": ["내일 서울에서 넷플릭스 오리지널 기묘한 이야기 시리즈 시즌 1 전체를 밤 11시에 시작하면?"], "faults": [], "expect": {"status": "completed"}},
    "missing_conditions": {"kind": "필수 조건 누락", "messages": ["Stranger Things 정주행하고 싶어"], "faults": [], "expect": {"status": "needs_input", "tools": 0, "worker_llm": 0}},
    "sunrise_breach": {"kind": "제약 불충족 (판정 FAILED)", "messages": ["내일 서울에서 Stranger Things 시즌 1 전체를 새벽 2시에 시작하면 일출 전에 끝날까?"], "faults": [], "expect": {"status": "completed", "verdict": "FAILED", "replans": 1, "alternatives": 4}},
    # 실제 TVMaze 데이터에서 러닝타임이 비어 있는 회차(탐색으로 확인: The Rings of Power 시즌 3 의 8화). 데이터는 시간이 지나며 채워질 수 있다
    "excluded_episode": {"kind": "제외 후보와 사유 (러닝타임이 비어 있는 실제 회차)", "messages": ["내일 서울에서 The Lord of the Rings: The Rings of Power 시즌 3 전체를 밤 11시에 시작하면 일출 전에 끝날까?"], "faults": [],
                         "expect": {"status": "completed", "answer_has": "8화는 러닝타임 정보가 없어 계산에서 제외했어요"}},
    "ambiguous_place": {"kind": "모호한 도시 (되묻기)", "messages": ["내일 Springfield에서 The Simpsons 시즌 1 전체를 밤 11시에 시작하면?"], "faults": [], "expect": {"status": "needs_input", "worker_llm": 0}},
}
COMPARE = ["one_shot", "korean_title", "native_title_no_result", "noisy_title_no_result", "replan_upstream", "replan_limit"]


def load_llm(unavailable=False):
    if unavailable:
        return UnavailableLLM()
    cfg = dotenv_values(ROOT / ".env")
    if not all(cfg.get(k) for k in ("GMS_API_KEY", "GMS_BASE_URL", "GMS_MODEL")):
        sys.exit("backend/.env 에 GMS 설정이 없습니다")
    return GmsLLM(cfg["GMS_API_KEY"], cfg["GMS_BASE_URL"], cfg["GMS_MODEL"])


def execute(llm, messages, faults, worker_llm=True, verifier=True):
    """새 앱·새 임시 DB·새 HTTP 캐시로 시나리오를 한 번 실행한다."""
    events = []
    bus._subscribers.clear()
    http_client.set_http(FaultyHttp(http_client.LiveHttp(), faults))
    with tempfile.TemporaryDirectory() as tmp:
        client = TestClient(create_app(str(Path(tmp) / "scenario.db"), llm=llm, worker_llm=worker_llm, verifier=verifier))
        bus.subscribe(events.append)
        issued = client.post("/api/session").json()
        client.headers.update({"X-Owner-Token": issued["owner_token"], "X-Session-Id": issued["session_id"]})
        runs = []
        for message in messages:
            started = time.perf_counter()
            run_id = client.post("/api/chat", json={"message": message}).json()["run_id"]
            while True:
                snap = client.get(f"/api/chat/runs/{run_id}").json()
                if snap["status"] in TERMINAL:
                    break
                time.sleep(0.05)
            snap["wall_s"] = round(time.perf_counter() - started, 2)
            snap["events"] = [e for e in events if e["payload"].get("run_id") == run_id]
            runs.append(snap)
        raid_ok = client.post("/api/raid/judge", json={"episodes": [{"runtime": 60}], "area": "Seoul", "date": "2026-11-21", "start": "23:00"}).status_code
        bus._subscribers.clear()
    http_client.set_http(http_client.LiveHttp())
    return runs, raid_ok


def summarize(snap):
    llm_calls = [e["payload"] for e in snap["events"] if e["event"] == "llm.call"]
    by_agent = {}
    for c in llm_calls:
        by_agent[c.get("agent") or c.get("purpose")] = by_agent.get(c.get("agent") or c.get("purpose"), 0) + 1
    result = snap["result"] or {}
    card = result.get("card") or {}
    return {
        "status": snap["status"], "error": (snap["error"] or {}).get("code"), "verdict": card.get("verdict"), "answer": result.get("text") or (snap["error"] or {}).get("message"),
        "steps": [(s["name"], s["status"], s["duration_ms"]) for s in snap["steps"]], "tool_calls": [(c["tool"], "reused" if c["reused"] else ("ok" if c["ok"] else c["code"])) for c in snap["tool_calls"]],
        "replans": [r["reason"] for r in snap["replans"]], "inspection": (snap["inspection"] or {}).get("status"), "findings": [f["rule"] for f in (snap["inspection"] or {}).get("findings", [])],
        "diagnosis": snap["diagnosis"], "llm_calls": len(llm_calls), "llm_by_agent": by_agent, "wall_s": snap["wall_s"],
        "messages": sum(1 for e in snap["events"] if e["event"] == "agent.msg"),
        # 서버가 기록한 실제 흐름 (사용자 문장 없음): 단계는 이름#시도, 제약·대안·재계획은 종류
        "flow": [f"{e['name'].upper()}#{e['attempt']}" if e["kind"] == "step" else (f"REPLAN#{e['n']}:{e['reason']}" if e["kind"] == "replan" else e["kind"].upper())
                 for e in snap.get("timeline", []) if e["kind"] in ("step", "replan", "constraint", "alternatives")],
        "alternatives": [{"kind": i["kind"], "changes": i["changes"], "verdict": i["judgement"]["verdict"], "buffer_min": i["judgement"]["buffer_min"]}
                         for i in ((card.get("alternatives") or {}).get("items") or [])],
    }


def check(expect, s):
    diffs = []
    for key, want in expect.items():
        if key == "answer_has":
            if want not in (s["answer"] or ""):
                diffs.append(f"응답에 {want!r} 가 없음")
            continue
        have = {"status": s["status"], "verdict": s["verdict"], "replans": len(s["replans"]), "error": s["error"], "tools": len(s["tool_calls"]), "worker_llm": s["llm_by_agent"].get("worker", 0), "alternatives": len(s["alternatives"])}[key]
        if have != want:
            diffs.append(f"{key}: 기대 {want!r}, 실제 {have!r}")
    return diffs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--compare-only", nargs="*", help="이 시나리오들만 A/B 비교를 다시 실행해 기존 results.json 에 합친다")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    llm = load_llm()
    out = {"scenarios": {}, "comparison": {}, "llm_unavailable": None}
    if (args.only or args.compare_only is not None) and (OUT / "results.json").exists():
        out = json.loads((OUT / "results.json").read_text(encoding="utf-8"))  # 일부만 다시 돌릴 때 이전 결과를 유지한다

    for name, sc in SCENARIOS.items():
        if args.only and name not in args.only:
            continue
        runs, raid_ok = execute(llm, sc["messages"], sc["faults"])
        sums = [summarize(r) for r in runs]
        out["scenarios"][name] = {"kind": sc["kind"], "messages": sc["messages"], "runs": sums, "diff": check(sc["expect"], sums[0]), "raid_judge_http": raid_ok}
        if name in ("one_shot", "replan_upstream"):
            (OUT / f"log-sample-{name}.json").write_text(json.dumps([{k: e[k] for k in ("ts", "event", "source", "level", "duration_ms", "payload")} for e in runs[0]["events"]], ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{name}] {sums[0]['status']} verdict={sums[0]['verdict']} replans={len(sums[0]['replans'])} {sums[0]['wall_s']}s diff={out['scenarios'][name]['diff']}", flush=True)

    if not args.only and args.compare_only is None:
        runs, raid_ok = execute(UnavailableLLM(), [SHOW], [])
        s = summarize(runs[0])
        out["llm_unavailable"] = {"status": s["status"], "error": s["error"], "answer": s["answer"], "raid_judge_http": raid_ok}
        print(f"[llm_unavailable] {s['status']} {s['error']} raid_judge={raid_ok}", flush=True)

    if not args.only:
        configs = {"A_phase7(worker_llm=off, verifier=off)": dict(worker_llm=False, verifier=False), "B_phase8(worker_llm=on, verifier=on)": dict(worker_llm=True, verifier=True)}
        for name in (args.compare_only if args.compare_only else COMPARE):
            sc = SCENARIOS[name]
            out["comparison"][name] = {}
            for label, flags in configs.items():
                sums = [summarize(execute(llm, sc["messages"], sc["faults"], **flags)[0][0]) for _ in range(args.reps)]
                out["comparison"][name][label] = {
                    "statuses": [s["status"] for s in sums], "verdicts": [s["verdict"] for s in sums], "replans": [len(s["replans"]) for s in sums],
                    "llm_calls": [s["llm_calls"] for s in sums], "llm_by_agent": sums[0]["llm_by_agent"], "wall_s": [s["wall_s"] for s in sums],
                    "median_wall_s": statistics.median(s["wall_s"] for s in sums), "inspection": sums[0]["inspection"], "answer": sums[0]["answer"]}
                print(f"[compare {name}] {label}: {out['comparison'][name][label]['statuses']} replans={out['comparison'][name][label]['replans']} llm={out['comparison'][name][label]['llm_calls']} median={out['comparison'][name][label]['median_wall_s']}s", flush=True)
    (OUT / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("저장:", OUT / "results.json")


if __name__ == "__main__":
    main()
