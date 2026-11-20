"""정상 경로 응답 시간 측정 (실제 GMS · 실제 외부 API · 임시 DB). 병렬 작업 묶음을 켠 경우와 끈 경우를 같은 요청으로 비교한다.

    .venv/bin/python -m scripts.measure_latency [--reps 5]

단계별 시간은 서버가 기록한 실행 타임라인에서 읽는다. 외부 API 응답 시간은 매번 달라서 한 번의 값이 아니라 중앙값과 범위를 보고한다.
"""

import argparse
import json
import os
import statistics
from pathlib import Path

os.environ.setdefault("DAWNBREAK_DB", ":memory:")

from app.agent import worker  # noqa: E402
from scripts.verify_scenarios import SHOW, execute, load_llm  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "reports" / "scenarios" / "latency.json"


def step_ms(run, name):
    return sum(e["duration_ms"] or 0 for e in run["timeline"] if e["kind"] == "step" and e["name"] == name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    args = ap.parse_args()
    llm = load_llm()
    out = {}
    for label, parallel in (("순차(변경 전)", False), ("병렬(변경 후)", True)):
        worker.PARALLEL = parallel
        rows = []
        for _ in range(args.reps):
            run = execute(llm, [SHOW], [])[0][0]
            rows.append({"wall_s": run["wall_s"], "analyze_ms": step_ms(run, "analyze"), "execute_ms": step_ms(run, "execute"), "judge_ms": step_ms(run, "judge"),
                         "tool_calls": len([c for c in run["tool_calls"] if not c["reused"]]), "llm_calls": len([e for e in run["events"] if e["event"] == "llm.call"]),
                         "photon_calls": len([e for e in run["events"] if e["event"] == "api.request" and e["source"] == "photon"]), "status": run["status"], "verdict": (run["result"] or {}).get("card", {}).get("verdict")})
        out[label] = {"runs": rows, "median_wall_s": statistics.median(r["wall_s"] for r in rows), "min_wall_s": min(r["wall_s"] for r in rows), "max_wall_s": max(r["wall_s"] for r in rows),
                      "median_execute_ms": statistics.median(r["execute_ms"] for r in rows)}
        print(label, {k: v for k, v in out[label].items() if k != "runs"}, [r["status"] for r in rows], flush=True)
    worker.PARALLEL = True
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
