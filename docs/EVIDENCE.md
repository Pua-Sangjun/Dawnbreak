# 증빙 색인 (셀프 체크리스트 ↔ 파일)

체크리스트 32개 항목을 증빙 파일과 대응시킨 표다. **스크린샷은 모두 실제 브라우저(Chromium)에서 실제 서버로 캡처한 것**이고 합성한 화면은 없다. 재계획·상한·Tool 실패 화면은 실제 외부 API 앞에 실패를 끼워 넣은 **장애 주입 서버**(`backend/scripts/fault_server.py`)로 만들었다. 화면 증빙이 없는 항목은 테스트·실행 로그가 증빙이며, 그렇다고 표시했다.

경로 기준: 스크린샷 `docs/screenshots/`, 증빙 `docs/evidence/`, 로그 `docs/log-samples/`, 시나리오 `docs/VERIFICATION_SCENARIOS.md`, 테스트 `backend/tests/`·`frontend/tests/`.

## 스크린샷 목록

| 파일 | 내용 |
|---|---|
| `01-command-center.png` | Command Center |
| `02-intel-database.png` | Intel Database — Stranger Things 검색 결과 |
| `03-console-empty.png` | Commander Console 빈 상태(예시) |
| `04-console-running.png` | 실행 중 — "지금: ANALYZE 진행 중"과 단계 진행 표시 |
| `05-agent-normal-run.png` | Agent 정상 실행(5단계 완료, 재계획 없음 → 흐름 표시 없음) |
| `06-console-to-setup.png` | Console → Raid Setup 초안 이어받기(작품·에피소드·도시·날짜·시작, 서버가 다시 계산한 판정) |
| `07-raid-setup-saved.png` | Raid 저장 완료(`?raid=1`) |
| `08-raid-analysis.png` | Raid Analysis |
| `09-raids.png` | Raids 목록 |
| `10-mission-log-agent.png` | Mission Log — AGENT 이벤트 |
| `11-system-monitor.png` | System Monitor — Agent 요약 |
| `12-cancel.png` | 실행 중 취소 — "요청을 취소했어요.", `EXECUTE 중단됨` |
| `13-error-retry.png` | 서버가 끊겼을 때 오류 안내와 "다시 시도" |
| `14-recovered-after-retry.png` | 서버 복구 후 "다시 시도" 한 번으로 같은 요청이 완료됨 |
| `15-agent-replan-recovered.png` | **재계획 발생 후 복구**(데스크톱 1440): `PLAN #1 → EXECUTE #1 ✕ → REPLAN #1/3 → … → EXECUTE #3 ✓` |
| `16-agent-replan-mobile-375.png` | 같은 흐름, 모바일 375 터치 |
| `17-agent-replan-tablet-900.png` | 같은 흐름, 태블릿 900 |
| `18-agent-replan-limit.png` | **재계획 상한 도달(실패)**: `REPLAN #3/3` → 상한 도달 → 종료 + 원인 진단 |
| `19-api-docs.png` | FastAPI `/docs` — 로그 API 는 GET·GET·DELETE 뿐 |
| `20-llm-key-missing.png` | LLM 키가 없을 때 안내(`ANALYZE ✕ LLM NOT_CONFIGURED`) |
| `21-excluded-episode.png` | **제외 후보와 사유**(실제 TVMaze 데이터): "8화는 러닝타임 정보가 없어 계산에서 제외했어요." |
| `22-raid-edit.png`, `22-raid-edit-overwrite-confirm.png` | Raid 수정 모드에서 시작 시각을 바꾸면 서버가 판정을 다시 계산하고, 저장하면 ‘정말 덮어쓰기 / 취소’ 2단계 확인이 나타난다 |
| `23-raids-after-edit.png` | 수정 저장 뒤 목록(#2 시작 22:00 → 21:30, #1 은 그대로) |
| `24-raid-delete-confirm.png`, `25-raids-after-delete.png` | 삭제 2단계 확인(‘정말 삭제 / 취소’)과 삭제 뒤 목록(#1 만 남고 ‘겹침’ 표시가 사라짐) |
| `console-mobile-375-touch.png`, `setup-handoff-mobile-375-touch.png`, `console-to-setup-desktop.png` | 이전 단계에서 캡처한 모바일 터치 Console→Setup 과 데스크톱 Console→Setup (현재 UI 와 같은 흐름) |

## 체크리스트 항목별

| # | 요구 | 증빙 |
|---|---|---|
| 1 | Tool 명세·종류 구분·정상/실패 호출 | `evidence/tool-calls.md`(목록과 Tool 별 정상·실패 반환값, 실제 호출), `TOOLS.md`, `tests/test_checklist_items.py` |
| 2 | 기준 날짜 기본값, 요청 vs 실제 기준 | `tests/test_tools.py`(날짜 모드 3건), `evidence/tool-calls.md`(`search_candidates` 실패 호출) |
| 3 | 식별자로 상세, 빈 속성은 비움 | `tests/test_tools.py`, `evidence/tool-calls.md` |
| 4 | 보조 정보 검색, 결과 없음 형식 | `tests/test_tools.py`, `evidence/tool-calls.md`(`search_places`) |
| 5 | 조건 추출·비움 | `tests/test_agent.py`, `log-samples/one_shot.json`(`agent.analyze`), `VERIFICATION.md` §2(실제 GMS 반복 점검) |
| 6 | 계획·Tool 순서, Tool 불필요 요청, 그래프 | `evidence/graph.mmd`, `AGENT_DESIGN.md`, `VERIFICATION_SCENARIOS.md` §1 #5(인사 요청) |
| 7 | 결과 전달, Tool 실패 후에도 지속 | `VERIFICATION_SCENARIOS.md` §1 #4·§3, `log-samples/replan_upstream.json`, 스크린샷 `15`, `18` |
| 8 | 계산 값과 판단 기준 일치, 없는 값은 역산 | `VERIFICATION_SCENARIOS.md` §1(#1·#10), `tests/test_judge.py`, `test_missing_start_gives_reverse_calculation_only` |
| 9 | **(감사 결과: 실패)** 재계획과 결과 재사용 — 결과 재사용과 Tool 실패 기반 재계획만 증빙됨. 제약 불충족 시 대안 탐색은 없음. | 스크린샷 `15`(재계획 2회 뒤 복구), `log-samples/replan_upstream.json`, `test_followup_reuses_resolved_data_and_minimizes_calls` |
| 10 | **(감사 결과: 미확인)** 상한 도달 — Tool 장애 주입으로만 확인. 확인 방법이 요구한 ‘충족할 수 없는 조건의 요청’에서는 재계획이 일어나지 않는다. | 스크린샷 `18`, `VERIFICATION_SCENARIOS.md` §1 #3, `test_replan_cap_semantics`, `test_agent_timeline.py` |
| 11 | 후속 요청 반영 | `VERIFICATION_SCENARIOS.md` §1 #4.2, `tests/test_context.py`, 스크린샷 `14` |
| 12 | 제외 후보와 사유 | 스크린샷 `21`(실제 TVMaze 데이터: Rings of Power 시즌 3 의 8화), `VERIFICATION_SCENARIOS.md` §1 `excluded_episode`, `test_excluded_episodes_are_named_in_the_agent_answer` |
| 13 | (해당 도메인만) | 해당 없음 |
| 14 | 이벤트 발행·저장, 세션 분리, LLM 판단·이유 | `log-samples/*.json`, 스크린샷 `10`, `tests/test_session_security.py` |
| 15 | 로깅 Agent 없이 동작 | `tests/test_checklist_items.py::test_main_agent_works_without_the_logging_agent_subscribed` |
| 16 | 로깅 Agent 의 LLM 미호출 | `test_logging_agent_never_calls_an_llm_while_collecting` |
| 17 | 원본 이벤트 보존, 저장 실패에도 지속 | `test_logging_failure_does_not_break_judging`, `test_events_never_contain_message_text_or_credentials` |
| 18 | 로그 조회·삭제, 수정 API 없음 | 스크린샷 `19`, `test_no_api_modifies_stored_logs`, `API.md` |
| 19 | Raid 저장·겹침 알림 | `tests/test_raids.py`, 스크린샷 `07`, `09` |
| 20 | 수정·삭제와 목록 반영 | 스크린샷 `22`~`25`, `tests/test_raids.py`, `RaidsView.test.js` |
| 21 | API 경로 분리, 화면이 API 호출 | `API.md`, 스크린샷 `19`, `evidence/network-requests.md` |
| 22 | 실행 단계·Tool 이력, 재계획 지점, 처리 중, 실패·키 누락 안내 | 스크린샷 `04`(처리 중), `15`·`16`·`17`(재계획 지점), `18`(상한·실패), `13`(오류), `20`(키 누락), `tests/components/AgentFlow.test.js` |
| 23 | **(감사 결과: 미확인)** 대표 시나리오 — 재계획·상한 유형이 장애 주입으로만 존재. | `VERIFICATION_SCENARIOS.md` §1(12개 시나리오: 응답·로그·재계획·시간·기대와의 차이) |
| 24 | 실행 로그 샘플 | `log-samples/one_shot.json`·`replan_upstream.json`, `VERIFICATION_SCENARIOS.md` §5·§6 |
| 25 | 키·오류 상세 노출 없음 | `VERIFICATION.md` §6, 스크린샷 `13`·`20`(안내 문장만) |
| 26 | 모듈 분리·출처·이용 조건 | `README.md`(약관 출처·확인일) |
| 27 | **(감사 결과: 실패)** 제출물 전체 — 필수 F3009 미충족. | 이 색인, `VERIFICATION.md`, `evidence/test-results.txt` |
| 28 | F3020 | `tests/test_agent_roles.py`, `tests/test_monitor_agent.py`, 스크린샷 `18`(진단), `VERIFICATION_SCENARIOS.md` §1(진단 예) |
| 29 | F3021 Agent 별 LLM·메시지 | `AGENT_DESIGN.md` §3, `log-samples/*.json`(`agent.msg`·`llm.call` 의 `agent`), `tests/test_agent_roles.py` |
| 30 | F3021 Worker 조건과 전후 비교 | `VERIFICATION_SCENARIOS.md` §4, `tests/test_agent_roles.py` |
| 31 | F3022 | 해당 없음(선택하지 않음) |
| 32 | F3023 | `tests/test_calendar.py`, `TOOLS.md`. Google 연동은 미확인 |
