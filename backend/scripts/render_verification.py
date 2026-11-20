"""reports/scenarios/results.json 과 log-sample-*.json 으로 docs/VERIFICATION_SCENARIOS.md 와 docs/log-samples/ 를 만든다.

    .venv/bin/python -m scripts.render_verification

수치를 손으로 옮기지 않기 위한 생성기다. 값은 verify_scenarios.py 가 실제 GMS·실제 외부 API 로 실행해 기록한 것이다.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT.parent / "docs"
SRC = ROOT / "reports" / "scenarios"


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def verdict_name(v):
    return {"SUCCESS": "Raid Cleared", "CAUTION": "Raid Cleared(여유 적음)", "FAILED": "Sunrise Breach", None: "-"}.get(v, str(v))


def tool_summary(calls):
    return ", ".join(f"{t}:{s}" for t, s in calls) or "(없음)"


def log_table(events):
    t0 = datetime.fromisoformat(events[0]["ts"])
    rows = ["| +ms | 이벤트 | 출처 | 내용 |", "|---:|---|---|---|"]
    for e in events:
        p = e["payload"]
        keys = {k: v for k, v in p.items() if k not in ("run_id", "tasks", "results") and v not in (None, [], {})}
        if "tasks" in p:
            keys["tasks"] = " → ".join(t["tool"] for t in p["tasks"])
        if "results" in p:
            keys["results"] = ", ".join(f"{r['id']}:{r['status']}" for r in p["results"])
        ms = round((datetime.fromisoformat(e["ts"]) - t0).total_seconds() * 1000)
        dur = f" ({e['duration_ms']}ms)" if e.get("duration_ms") is not None else ""
        rows.append(f"| {ms} | {e['event']}{dur} | {e['source']} | {cell(', '.join(f'{k}={v}' for k, v in keys.items()))[:200]} |")
    return "\n".join(rows)


def main():
    r = json.loads((SRC / "results.json").read_text(encoding="utf-8"))
    out = ["# 대표 시나리오 검증과 F3021 전후 비교 (자동 생성)", "",
           "> `backend/scripts/verify_scenarios.py` 가 **실제 GMS 와 실제 외부 API**(임시 DB)로 실행해 기록한 값을 `scripts/render_verification.py` 가 옮긴 것이다. 직접 고치지 않는다.",
           "> **장애 주입** 표시가 있는 시나리오는 실제 외부 API 앞에서 일부 호출을 일부러 실패시킨 것이다(재계획·상한·Tool 실패를 만들기 위해). 나머지는 주입 없이 실제 응답 그대로다.", "",
           "## 1. 대표 시나리오 (요청별 결과)", "",
           "| # | 유형 | 요청 | 최종 응답(요약) | 단계 | Tool 호출 | 재계획 | 검증 | LLM 호출(Agent별) | 처리 시간 | 기대와의 차이 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for i, (name, sc) in enumerate(r["scenarios"].items(), 1):
        for k, s in enumerate(sc["runs"]):
            msg = sc["messages"][k]
            answer = s["answer"] or "-"
            steps = " ".join(f"{n[0].upper()}{'✓' if st == 'done' else ('–' if st == 'skipped' else '✕')}" for n, st, _ in s["steps"])
            diff = "없음" if not sc["diff"] else "; ".join(sc["diff"])
            out.append(f"| {i}{'.' + str(k + 1) if len(sc['runs']) > 1 else ''} | {cell(sc['kind'])} | {cell(msg)} | {cell(verdict_name(s['verdict']) + ' — ' if s['verdict'] else '')}{cell(answer)[:170]} | {steps} | {cell(tool_summary(s['tool_calls']))} | {len(s['replans'])} {cell(','.join(s['replans']))} | {s['inspection']}{(' ' + ','.join(s['findings'])) if s['findings'] else ''} | {s['llm_calls']} {cell(json.dumps(s['llm_by_agent'], ensure_ascii=False))} | {s['wall_s']}s | {diff} |")
    out += ["", "단계 표기: A=ANALYZE P=PLAN E=EXECUTE J=JUDGE R=RESPOND, ✓ 완료 · – 건너뜀 · ✕ 실패. Tool 표기: `이름:ok|재사용|실패코드`.", ""]
    breach = r["scenarios"]["replan_limit"]["runs"][0]
    if breach["diagnosis"]:
        out += ["### 이상 판정된 실행의 원인 진단 예 (상한 도달 시나리오, 실제 GMS 응답)", "", f"- 규칙 판정: {', '.join(breach['findings'])}", f"- 진단(LLM, 판정과 별개): {breach['diagnosis'].get('text') or breach['diagnosis']}", ""]
    lu = r["llm_unavailable"]
    out += ["## 2. LLM 키가 없을 때 (체크리스트 #22 ‘API 키 누락’)", "", f"- 대화 요청: 상태 `{lu['status']}`, 오류 코드 `{lu['error']}`, 응답: {lu['answer']}", f"- 같은 시점의 Raid 판정 API(`POST /api/raid/judge`) HTTP {lu['raid_judge_http']} — 대화 기능이 꺼져도 Raid 기능은 영향 없음", ""]
    tf = r["scenarios"]["tool_failure"]["runs"]
    out += ["## 3. Tool 하나가 실패한 뒤 이어서 다른 요청 (체크리스트 #7)", "", f"- Open-Meteo 를 항상 실패시킨 상태에서 첫 요청: `{tf[0]['status']}`, 판정 {verdict_name(tf[0]['verdict'])}, 재계획 {len(tf[0]['replans'])}회, 날씨 Tool 결과 `{[s for t, s in tf[0]['tool_calls'] if False] or [c for c in tf[0]['tool_calls'] if c[0] == 'get_night_weather']}`",
            f"- 같은 세션의 다음 요청(\"{r['scenarios']['tool_failure']['messages'][1]}\"): `{tf[1]['status']}`, 판정 {verdict_name(tf[1]['verdict'])}, 서비스는 중단되지 않았다", ""]

    out += ["## 4. 구조 전환 전후 비교 (F3021)", "",
            "A = Worker LLM 끔 + 실행 중 검증 끔(Phase 7 구조), B = 둘 다 켬(Phase 8 구조). 같은 요청을 각 3번실행했다. LLM 호출은 요청 1건당 `llm.call` 이벤트 수(Planner·Worker·로깅 Agent 합), 시간은 요청부터 종료까지 실측 중앙값이다.", "",
            "| 시나리오 | 구조 | 결과(3회) | 재계획(3회) | 요청당 LLM 호출 | Worker LLM | 응답 시간(중앙값) |", "|---|---|---|---|---|---|---|"]
    for name, cfgs in r["comparison"].items():
        for label, c in cfgs.items():
            out.append(f"| {cell(r['scenarios'][name]['kind'])} (`{name}`) | {label[:1]} | {' / '.join(c['statuses'])} | {c['replans']} | {c['llm_calls']} | {c['llm_by_agent'].get('worker', 0)} | {c['median_wall_s']}s |")
    cmp = r["comparison"]
    done = lambda name, k: f"{sum(s == 'completed' for s in cmp[name][k]['statuses'])}/{len(cmp[name][k]['statuses'])}"
    keyA, keyB = [k for k in cmp["one_shot"] if k.startswith("A")][0], [k for k in cmp["one_shot"] if k.startswith("B")][0]
    llm = lambda name, k: f"{min(cmp[name][k]['llm_calls'])}~{max(cmp[name][k]['llm_calls'])}"
    out += ["", "### 읽는 법과 한계", "",
            f"- **효과가 보이는 곳**: 실제 TVMaze 가 첫 검색에서 `NO_RESULT` 를 낸 요청에서만 차이가 난다. `native_title_no_result` 는 완료 A {done('native_title_no_result', keyA)} → B {done('native_title_no_result', keyB)}, `noisy_title_no_result` 는 A {done('noisy_title_no_result', keyA)} → B {done('noisy_title_no_result', keyB)}. A 는 다른 검색어가 없어 사용자에게 되묻고 끝나고, B 는 Worker LLM 이 영문 원제로 고쳐 같은 Tool 을 다시 불러 재계획 없이 완료한다. 대가는 요청당 LLM 호출(A {llm('native_title_no_result', keyA)} → B {llm('native_title_no_result', keyB)}, noisy 는 B {llm('noisy_title_no_result', keyB)})과 응답 시간 증가(약 4초 → 약 11~12초)다.",
            "- **차이가 없는 곳**: 정상 경로·한글 제목(`korean_title`)·일시 장애(`replan_upstream`)·상한 도달은 A 와 B 가 같다. 한글 제목은 ANALYZE 의 LLM 이 이미 영문 원제로 정규화하고 TVMaze 도 별칭을 풀어 주기 때문에 첫 검색이 성공한다(Worker LLM 이 필요 없다).",
            "- **정상 경로에서 Worker LLM 호출은 0회**, 치명적 실패(`UPSTREAM`)·필수 조건 누락(`missing_conditions`)·모호한 도시(`ambiguous_place`)에서도 0회다(위 표의 Worker LLM 열, 단위 테스트 `test_worker_llm_is_not_called_for_fatal_missing_or_ambiguous`).",
            "- **수정 전 결과(정직한 기록)**: 첫 실행에서 `noisy_title_no_result` 는 B 가 3번 모두 되묻기로 끝났고(A 는 1/3 완료) 요청당 LLM 호출이 5회였다. 호출 기록을 보니 Worker LLM 이 `Stranger Things Netflix series` 처럼 군더더기를 붙인 검색어로 재시도 2회를 소진했고, 이어 Planner 의 규칙 기반 변형(`넷플릭스 오리지널`)이 Worker LLM 을 다시 불러 `Netflix series` 로 표류했다. 그래서 (a) 프롬프트에 ‘영어 원제만, 단어를 덧붙이지 않는다’를 명시하고 (b) 재시도 예산과 시도한 검색어를 재계획을 넘어 실행 단위로 누적(작업 종류당 2회)하도록 고쳤다. 고친 뒤 이 두 시나리오만 4회씩 다시 돌렸을 때는 B 가 두 시나리오 모두 4/4 완료였다. 위 표는 그 뒤 코드를 동결하고 전체를 다시 돌린 최종 결과이며, 여기서 `noisy_title_no_result` 의 B 는 1회가 되묻기로 끝났다(그 실행은 LLM 호출이 1회뿐이라 Worker LLM 이 호출되지 않았다. 되묻기 사유는 기록하지 않아 원인은 확인하지 못했고, 요청 분석(ANALYZE)의 출력이 매번 조금 달라지는 것과 관련 있을 가능성이 있다). 같은 코드에서도 결과가 달라질 수 있다는 뜻이므로 표본 3~4회로 비율을 일반화하지 않는다.",
            "- **검증 기반 재구성은 같은 계획을 반복하지 않는다.** 일시 장애가 복구된 뒤 검증이 ‘같은 호출 반복’을 찾아도 Planner 가 다시 구성한 목록이 남은 작업과 같으면 재계획하지 않는다(재계획 카운터도 쓰지 않는다). 그래서 `replan_upstream`(검색 1회 실패)은 A·B 모두 재계획 1회다. 이전 단계에서는 이런 경우 재계획을 1번 더 소모했다. 실제 실행에서는 재구성 결과가 달라지는 경우가 없어, ‘다르면 재계획한다’는 경로는 재구성 결과를 주입한 단위 테스트로만 확인했다.", ""]

    shutil.rmtree(DOCS / "log-samples", ignore_errors=True)
    (DOCS / "log-samples").mkdir(parents=True)
    for name, title in (("one_shot", "대표 요청 1건의 전체 실행 로그 (한 번에 충족)"), ("replan_upstream", "재계획이 발생한 사례 (장애 주입: TVMaze 검색 1회 실패)")):
        events = json.loads((SRC / f"log-sample-{name}.json").read_text(encoding="utf-8"))
        shutil.copy(SRC / f"log-sample-{name}.json", DOCS / "log-samples" / f"{name}.json")
        sc = r["scenarios"][name]
        out += [f"## {'5' if name == 'one_shot' else '6'}. {title}", "", f"요청: “{sc['messages'][0]}”", "", f"원본 이벤트(JSON): `docs/log-samples/{name}.json` — 메시지 원문·키는 기록되지 않는다(이벤트에는 길이만 남는다).", "", log_table(events), ""]
    (DOCS / "VERIFICATION_SCENARIOS.md").write_text("\n".join(out), encoding="utf-8")
    print("docs/VERIFICATION_SCENARIOS.md, docs/log-samples/ 생성")


if __name__ == "__main__":
    main()
