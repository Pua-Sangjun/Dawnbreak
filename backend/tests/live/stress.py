"""실제 GMS 분석 호출을 케이스별로 N번 반복해 실패율과 실패 사례를 모은다 (재시도 없음, 모든 시도를 기록).

    DAWNBREAK_LIVE=1 .venv/bin/python -m tests.live.stress --n 12 --workers 3

출력: reports/live/stress.jsonl (시도마다 한 줄) 과 요약 표. 키·주소·모델명은 기록하지 않는다.
분류: ok · format_error(구조 파싱 실패) · semantic_error(검증 통과 구조가 기대와 다름) · api_error · timeout
"""

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import dotenv_values

from app.agent import analyzer
from app.agent.llm import GmsLLM, LLMError
from tests.live.cases import CASES, TODAY, check

ROOT = Path(__file__).resolve().parents[2]
CLASS = {"TIMEOUT": "timeout", "BAD_OUTPUT": "format_error"}


def attempt(llm, case_id, n):
    message = CASES[case_id]["message"]
    started = time.perf_counter()
    row = {"case": case_id, "n": n, "class": "ok", "problems": [], "raw": None, "error": None, "cause": None}
    try:
        raw = llm.analyze(message, {"today": TODAY})
    except LLMError as exc:
        row.update({"class": CLASS.get(exc.code, "api_error"), "error": exc.code, "cause": exc.cause_type})
    else:
        out = analyzer.validate_analysis(raw, message, TODAY)
        row.update({"raw": raw, "slots": out["slots"], "dropped": out["dropped"], "problems": check(case_id, out)})
        if row["problems"]:
            row["class"] = "semantic_error"
    row["duration_s"] = round(time.perf_counter() - started, 2)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--cases", nargs="*", default=list(CASES))
    ap.add_argument("--out", default=str(ROOT / "reports" / "live" / "stress.jsonl"))
    args = ap.parse_args()
    cfg = dotenv_values(ROOT / ".env")
    if not all(cfg.get(k) for k in ("GMS_API_KEY", "GMS_BASE_URL", "GMS_MODEL")):
        sys.exit("backend/.env 에 GMS 설정이 없습니다")
    llm = GmsLLM(cfg["GMS_API_KEY"], cfg["GMS_BASE_URL"], cfg["GMS_MODEL"])
    jobs = [(c, i) for c in args.cases for i in range(args.n)]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with ThreadPoolExecutor(args.workers) as pool, open(args.out, "a", encoding="utf-8") as f:
        for row in pool.map(lambda j: attempt(llm, *j), jobs):
            rows.append(row)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
    table = defaultdict(Counter)
    for r in rows:
        table[r["case"]][r["class"]] += 1
    print(f"{'case':22s} " + " ".join(f"{k:>14s}" for k in ("ok", "format_error", "semantic_error", "api_error", "timeout")))
    for case, counts in table.items():
        print(f"{case:22s} " + " ".join(f"{counts.get(k, 0):>14d}" for k in ("ok", "format_error", "semantic_error", "api_error", "timeout")))
    bad = [r for r in rows if r["class"] != "ok"]
    print(f"총 {len(rows)}회, 실패 {len(bad)}회 -> {args.out}")


if __name__ == "__main__":
    main()
