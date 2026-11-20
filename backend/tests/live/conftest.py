"""실제 GMS 테스트의 결과를 테스트 단위로 남긴다 (P0: 실패한 테스트 이름과 원인을 잃지 않기 위해).

- 테스트마다 한 줄(JSONL): 실행 id, 테스트 id, 결과, 소요 시간, 예외 유형, 분류, 관찰 기록
- 재시도 플러그인은 쓰지 않는다. 한 번 실패한 것은 실패로 남는다.
- 기록에는 키·주소·모델명을 넣지 않는다. 입력 문장은 cases.py 의 고정 테스트 문장이다.
- 분류: format_error(구조 파싱 실패) · semantic_error(구조는 맞지만 기대와 다름) · api_error · timeout · test_error
"""

import json
import os
import time
from pathlib import Path

import pytest

from tests.live.recorder import OBSERVATIONS

REPORT_DIR = Path(__file__).resolve().parents[2] / "reports" / "live"
RUN_ID = os.getenv("DAWNBREAK_LIVE_RUN") or time.strftime("%Y%m%dT%H%M%S")


def classify(exc_type, message):
    if exc_type == "LLMError":
        code = (message or "").split(":")[0]
        return {"TIMEOUT": "timeout", "BAD_OUTPUT": "format_error"}.get(code, "api_error")
    if exc_type == "AssertionError":
        return "semantic_error"
    return "test_error"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if os.getenv("DAWNBREAK_LIVE") != "1" or report.outcome == "skipped":
        return  # 실제 GMS 를 부르지 않은 실행(건너뜀)은 기록하지 않는다
    if report.when != "call" and not (report.when == "setup" and report.outcome != "passed"):
        return
    exc = call.excinfo
    exc_type = exc.type.__name__ if exc else None
    detail = None
    if exc:
        value = exc.value
        detail = (getattr(value, "code", None) or str(value).splitlines()[0] if str(value) else "")[:300]
        if exc_type == "LLMError":
            detail = f"{value.code}:{getattr(value, 'cause_type', None)}"
    row = {"run": RUN_ID, "test": item.nodeid, "outcome": report.outcome, "duration_s": round(report.duration, 2),
           "exception": exc_type, "detail": detail, "class": classify(exc_type, detail) if exc else None, "observations": list(OBSERVATIONS)}
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    with open(REPORT_DIR / "results.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    OBSERVATIONS.clear()
