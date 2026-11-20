# 요구사항 정의서 — 충족 현황

> 원문: `AI코어프로젝트_3회차_요구사항정의서.pdf`. 도메인·선택 근거·기획 검증은 [PROJECT_ANALYSIS.md](PROJECT_ANALYSIS.md), [API_RESEARCH.md](API_RESEARCH.md)(외부 API 호출 확인·출처·이용 조건·설계 변경)를 본다.
> 상태 표기: **충족** = 구현하고 테스트 또는 실행으로 확인함 · **부분** = 일부만 · **미구현** = 하지 않음(사유 명시). 확인하지 않은 것은 충족으로 적지 않는다.

## 도메인과 선택한 심화

- 도메인: TV 에피소드를 일출 전에 다 볼 수 있는지 계산하는 Raid(정주행) 계획. 제약 = 일출(마감), 외부 API = TVMaze · Sunrise-Sunset · Open-Meteo · Photon.
- 선택한 심화: **F3020 · F3021 · F3023(로컬 구현체까지)**. F3022 는 선택하지 않았다(아래).

## 필수 기능 (F3001 ~ F3019)

> **최종 감사 결과**: F3009 미충족 조항은 Phase 8.2 에서 구현했다. 상세는 [SUBMISSION_AUDIT.md](SUBMISSION_AUDIT.md).

| ID | 요구 | 상태 | 구현 | 확인 |
|---|---|---|---|---|
| F3001 | Tool 명세·등록·실패 응답 형식, 외부/로컬 구분 | 충족 | `app/tools.py`(`TOOLS`, `TOOLS_FN`, `catalog()`, `ok/fail`), [TOOLS.md](TOOLS.md) | `tests/test_checklist_items.py`(모든 Tool 이 잘못된 입력에 실패 형식으로 반환, 종류 구분), `tests/test_tools.py` |
| F3002 | 후보 목록 Tool, 기준 날짜 기본값, 요청 vs 실제 기준 명시 | 충족 | `search_candidates`(제목 검색 / 날짜 편성 모드) | `tests/test_tools.py` 날짜 모드 3건(기본값=오늘, 빈 편성이면 오늘로 대체하고 `estimated`·`actual_date` 표기) |
| F3003 | 식별자로 상세, 빈 속성은 지어내지 않음 | 충족 | `get_show_details`, `get_show_runtime`(러닝타임 없으면 null, 전부 없으면 `NO_RUNTIME`) | `tests/test_tools.py`(`test_runtime_missing_is_not_invented` 등) |
| F3004 | 보조 정보 검색, 결과 없음 형식 | 충족 | `search_places`, `get_night_weather` | `tests/test_tools.py` |
| F3005 | 조건 추출, 없는 조건은 비움 | 충족 | `agent/analyzer.py`(근거 인용·상대 날짜 재계산·범위 검증) | `tests/test_agent.py`, 실제 GMS 반복 120회(`docs/evidence/raw/live-gms-stress-120.jsonl`) |
| F3006 | Tool·순서 계획, Tool 불필요 요청, 그래프 = 설계 문서 | 충족 | `agent/planner.py`, `agent/graph.py` | `test_smalltalk_uses_no_tools`, `GET /api/chat/graph`, [AGENT_DESIGN.md](AGENT_DESIGN.md) |
| F3007 | 결과 전달·실패 사유 기록·서비스 지속 | 충족 | `agent/worker.py`, `executor.call_tool` | `test_weather_failure_does_not_affect_verdict`, 시나리오 `tool_failure` |
| F3008 | 속성으로 계산·제약 비교, 없는 값은 지어내지 않음 | 충족 | `judge.py`(변경 없음), `analysis.py`, 시작 없을 때 역산 | `tests/test_judge.py`, `test_missing_start_gives_reverse_calculation_only` |
| F3009 | 제약 불충족 시 대안 탐색으로 계획 재구성, 확보한 결과 재사용, 상한 도달 시 사유 응답 | **충족 (Phase 8.2)** | `agent/alternatives.py`, `planner.make_alt_tasks`, `graph.judge_node`·`replan_node`·`alternatives_judge`, `executor.rejudge_same_dawn` | JUDGE 가 FAILED 를 확인하면 `CONSTRAINT_UNSATISFIED` 로 재계획(Tool 실패 재계획과 원인이 구분됨) → 시작 시각 앞당기기·회차 줄이기 후보를 `judge.py` 로 생성하고 기존 판정 경로로 재검증 → 원안과 대안을 함께 응답(원안은 바뀌지 않고 대안은 제안일 뿐). 날짜 변경은 근거가 없어 탐색하지 않음. 재사용·상한·예산: `test_agent_constraint.py`. 실제 GMS·API 시나리오 #10 3회 중 2회 통과(1회는 LLM 근거 누락으로 되묻기 — 안전한 실패) |
| F3010 | 직전 요청 반영, 바뀐 조건만 갱신 | 충족 | `agent/memory.py`(조건 SQLite 영속) | `tests/test_context.py`, `test_merge_conditions_resets_dependent_slots` |
| F3011 | 추천·보조 정보·판단 근거·제외 사유 제시 | 충족 | `agent/responder.py`(판정 카드, 날씨, 일정 충돌, 제외된 회차·불가 사유 안내) | `test_agent.py`, 브라우저 검증 |
| F3012 | 단계·Tool 이벤트 발행, 로깅 분리 | 충족 | `events.py`, `agent/runs.py`(Recorder) | `test_agent_events_cover_every_step_with_run_id_and_owner`, `test_main_agent_works_without_the_logging_agent_subscribed` |
| F3013 | 로깅 Agent 수집·저장, 세션 분리, LLM 미호출, 저장 실패 시 지속 | 충족 | `logging_agent.py` | `tests/test_events.py`, `test_logging_failure_does_not_break_judging`, `test_logging_agent_never_calls_an_llm_while_collecting` |
| F3014 | 로그 목록·상세·삭제, 수정 API 없음 | 충족 | `api/logs.py` | `test_no_api_modifies_stored_logs` |
| F3015 | Raid 저장 + 겹침 알림 | 충족 | `raid_store.py`, `api/raids.py` | `tests/test_raids.py` |
| F3016 | 수정·삭제, 화면 반영 | 충족 | 〃, `RaidsView` | `tests/test_raids.py`, `RaidsView.test.js` |
| F3017 | FastAPI 대화·계획 관리·로그 API 분리 | 충족 | `api/chat.py`, `api/raids.py`, `api/logs.py`, [API.md](API.md) | `/docs` 와 API.md(자동 생성) |
| F3018 | 대화 화면 | 충족 | `ConsoleView.vue`, Console → Raid Setup 연결 | `ConsoleView.test.js`, 브라우저 검증 |
| F3019 | 실행 단계·Tool 이력, 재계획 구분, 처리 중, 실패·키 누락 안내 | 충족 | `AgentSteps.vue`(실행 타임라인), `agent/runs.py`(`Recorder.timeline`) | `AgentFlow.test.js`(재계획 지점·정상 실행 무표시·상한 도달·진행 중 현재 작업·호환), `test_agent_timeline.py`, 브라우저 `docs/screenshots/15~18`. 재계획은 서버가 기록한 순서대로 `PLAN #n → EXECUTE #n(실패한 Tool·코드) → REPLAN #n/3(원인 Tool·실패 코드·직전 단계) → PLAN #n+1` 로 표시된다 |

## 비기능 (NF3001 ~ NF3007)

| ID | 상태 | 근거 |
|---|---|---|
| NF3001 키 관리 | 충족 | `GMS_*` 는 `backend/.env` 에서만 읽음, `.gitignore`, 저장소·로그·DB 에서 키 값 검색 결과 없음(VERIFICATION.md) |
| NF3002 화면 노출 | 충족 | 내부 예외 문구는 응답·로그에 올리지 않고 안내 문장만 나감(`test_unexpected_exception_is_not_exposed`) |
| NF3003 Tool 실패 처리 | 충족 | `run_tool` 이 예외를 실패 응답으로 변환, 실패 뒤 다음 요청 정상(시나리오 `tool_failure`) |
| NF3004 재계획 상한 | 충족 | 3회(최초 제외), 경계값 0·1·3·4·50 테스트 |
| NF3005 응답 시간 | **측정함, 합격 여부는 판단하지 않음** | 대표 요청 약 8~10초(ANALYZE 약 2초 + 외부 API 직렬 호출 약 5초). 수치는 VERIFICATION.md 에 있고 "사용에 지장이 없는지"는 사용자가 판단 |
| NF3006 모듈 분리 | 충족 | `frontend/` ↔ `backend/`, `agent/` 와 `tools.py` 분리 |
| NF3007 출처·이용 조건 | 충족 | README, [API_RESEARCH.md](API_RESEARCH.md) (공식 문서 기준, 제출 전 원문 재확인 권장 표시) |

## 심화 기능

| ID | 상태 | 내용 |
|---|---|---|
| F3020 | **충족** | 반복 호출·과도한 재계획·계획 외 Tool 호출을 규칙으로 식별, 근거가 없으면 「판정 불가」, 이상 실행에만 LLM 진단(판정과 분리 저장, 경고 수에 섞지 않음), 정상 실행엔 LLM 0회, 판단 결과(`inspection`)를 Planner 가 참조. `agent/inspector.py`, `agent/runs.py`, `tests/test_agent_roles.py`, `tests/test_monitor_agent.py` |
| F3021 | **충족** (한계 있음) | Planner/Worker/로깅 Agent 분리, 작업 목록·수행 결과 형식, Agent 별 LLM 호출 조건, Worker 의 LLM 판단(고정 인자 보호), 로깅 Agent 검증 → Planner 재구성, 메시지 로그, 전후 비교(VERIFICATION.md). 한계: 검증이 이상을 찾아도 재구성한 목록이 남은 작업과 같으면 재계획하지 않는다(실제 실행에서는 항상 그렇다). Worker 의 `skip` 은 "고칠 인자가 있는 선택 작업"에서만 가능한데 현재 계획에는 그런 작업이 없어 확장 지점으로만 있다(합성 작업으로 단위 테스트) |
| F3022 | **미구현** | 2회차에서 구축한 Vector DB 와 문서 수집 파이프라인이 작업 폴더에 없다. 가짜 색인으로 대신하지 않았다. 필요한 입력: 2회차 Vector DB(또는 수집 파이프라인 코드)와 색인할 문서 집합 |
| F3023 | **부분** | 충족: 일정 조회·등록 Tool 의 입출력 정의, 로컬 저장소 구현체(`calendar_store.py`), 등록 Tool 은 식별자만 받고 제목·시각은 Raid 에서 읽음, 구현체 교체 시 Tool 입출력 동일(메모리 구현으로 검증), 조회한 일정을 Agent 응답에 **판정과 별도로** 반영. 미구현: **Google Calendar 구현체**(OAuth 자격 증명이 없음). 인터페이스(`busy`, `insert`)는 같게 설계했지만 실제 Google 연동으로는 확인하지 못했다. UI 에는 등록 버튼이 없고 API(`POST /api/calendar/events`)로만 등록한다 |
