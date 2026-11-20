# Agent 설계 문서

DAWN BREAK 의 Commander Console 은 **LangGraph 상태 기계**로 동작한다. 원칙은 하나다: **판정은 LLM 이 아니라 `judge.py` 가 한다.** LLM 은 자연어를 조건으로 바꾸는 일(ANALYZE)과, 규칙으로 풀 수 없는 일부 상황에서만 쓴다.

코드 위치: `backend/app/agent/` — `graph.py`(그래프) · `planner.py` · `worker.py` · `executor.py`(호출 관문·선택 규칙·판정 호출) · `inspector.py`(로깅 Agent 검증) · `runs.py`(실행 관리·진단) · `memory.py` · `analyzer.py` · `responder.py` · `llm.py` · `schemas.py`.

## 1. 실행 단계와 단계별 입출력

```
analyze → plan → execute → verify → judge → respond
             ↑        │        │       │
             └─ replan ←────────┴───────┘     (복구 가능한 실패일 때만)
```

화면에 보이는 단계는 `analyze · plan · execute · judge · respond` 5개다(`schemas.STEPS`). `verify`(로깅 Agent 검증)와 `replan` 은 별도 노드이며 이벤트와 실행 상태(`inspection`, `replans`)로 남는다.

| 단계 | 입력 | 하는 일 | 출력(상태 갱신) | LLM |
|---|---|---|---|---|
| analyze | 사용자 메시지, 이전 조건 | LLM 이 `{intent, 조건 슬롯, evidence, ambiguities, intent_reason}` 를 낸다 → 코드가 검증(`validate_analysis`)하고 이전 조건과 합친다(`merge_conditions`) | `analysis`, `conditions`, 부족한 필수 조건이면 `clarification` | **호출** (Planner) |
| plan | 조건, 이미 확보한 `resolved` | 아직 모르는 것만 작업 목록으로 만든다 (`planner.make_tasks`) | `plan`(작업 목록) | 없음 (규칙) |
| execute | 작업 목록 | Worker 가 Tool 을 호출한다 (`worker.run_tasks`). **서로 의존하지 않는 두 묶음(작품 조회 체인 / 도시→날씨)은 병렬로** 돈다 | `resolved`(작품·시즌·회차·도시·날씨), `task_results`, 실패 시 `failure` | 조건부 (Worker, §3) |
| verify | 이 실행의 이벤트 | 로깅 Agent 가 규칙으로 이상 징후를 판정한다 (`inspector`) | `inspection`, 이상이면 `failure`(→ replan) | 없음 (규칙) |
| judge | 확정된 에피소드·도시·날짜·시작 | `analysis.analyze` → `judge.py` 로 판정, 이어서 일정 충돌 조회 | `judgement`, `judgement_hash`, `schedule` | 없음 |
| respond | 위 상태 전체 | Tool 결과로 채운 템플릿으로 답한다. 보조 설명(LLM)은 기본으로 끈다 | `result`(text, card) | 기본 없음 |

### 실행 타임라인 (F3019)

`Recorder` 는 단계 시작·종료, Tool 호출 시작·종료, 재계획, 검증, 차단(guard)을 **실제로 일어난 순서대로** `run.timeline` 에 남긴다(`seq`, `at_ms`). `GET /api/chat/runs/{id}` 가 이를 그대로 돌려주고, 화면은 이것만으로 흐름을 그린다(가짜 단계·임의의 재계획 시점 없음). 항목:

| kind | 내용 |
|---|---|
| `step` | `name`, `attempt`(그 단계의 몇 번째 실행), `status`(running/done/failed/skipped/interrupted), `duration_ms`, `summary` |
| `tool` | `tool`, `step`(어느 단계 안에서), `status`(running/ok/failed/reused/interrupted), `code`, `duration_ms` |
| `replan` | `n`(몇 번째), `reason`, `tool`+`code`(원인), `after`(어느 단계 뒤) |
| `verify` · `guard` | 로깅 Agent 검증 결과, 차단 종류(`replan_limit` 등) |

재계획·차단이 있었던 실행만 이 흐름을 펼쳐 보여 주고, 정상 실행은 기존의 간결한 5단계 목록만 보여 준다. 취소·시간 초과로 끝났을 때 열려 있던 항목은 `interrupted`(중단됨)로 닫는다. 기존 필드(`steps`, `tool_calls`, `replans`)는 그대로라 `timeline` 이 없는 응답도 화면이 처리한다.

## 2. 계획 수립과 재계획의 판단 조건

### 계획(Planner)

- 의도가 `plan_raid`/`ask_info` 가 아니면(인사·범위 밖) **작업이 없다 = Tool 을 부르지 않는다.**
- `plan_raid` 의 작업은 순서대로: `search_candidates`(작품) → `get_show_details`(시즌) → `get_show_runtime`(회차) → `search_places`(도시) → `get_night_weather`(시작 시각이 있고 예보 범위 안일 때, 선택) → `get_dawn`(JUDGE 가 수행) → `get_free_busy`(시작 시각이 있을 때, 선택, JUDGE 뒤).
- **이미 확보한 결과는 작업으로 만들지 않는다**(후속 질문에서 같은 Tool 을 다시 부르지 않음). 조건이 바뀌면 그 조건에서 파생된 결과만 버린다(`graph.invalidate`).
- 작업 형식: `{id, kind, tool, args, fixed, free, optional, purpose}`. `fixed` 는 바꿀 수 없는 인자, `free` 는 Worker 가 고칠 수 있는 인자(검색어뿐)다.
- 필수 조건(작품·도시·날짜)이 비면 Tool 을 부르지 않고 되묻는다. 시작 시각이 없으면 판정 대신 "늦어도 몇 시에 시작해야 하는지"만 역산한다. 모호하면(후보 여럿, 같은 이름의 먼 도시, 시즌 미지정) 임의로 고르지 않고 선택지를 보여 준다.

### 재계획(Planner)

재계획은 **최초 계획을 세지 않는다.** 아래일 때 카운터가 1 오르고 `plan` 으로 돌아간다. 카운터가 3(`MAX_REPLANS`)인 상태에서 또 필요하면 `REPLAN_LIMIT` 로 끝낸다 → 계획은 최대 4번, 같은 Tool·같은 입력은 최대 4번 호출된다.

| 원인 | 재계획 이유(`reason`) | 다음 계획에서 달라지는 것 |
|---|---|---|
| `UPSTREAM`(외부 서버·네트워크 오류) | `upstream_error` | 같은 작업을 다시 계획(0.4초×횟수 기다림) |
| `NO_RESULT` + 다른 검색어 변형이 남음 | `no_result_next_query` | 검색어 변형: 원문 → 괄호·연도·시즌 표현 제거 → 앞 두 단어 |
| 로깅 Agent 가 이상 판정(재계획 상한 전, 이상 종류마다 한 번) **그리고 Planner 가 다시 구성한 목록이 남은 작업과 다를 때만** | `verify_<rule>` | 남은 작업만 다시 구성 |
| 계획에 없던 Tool 호출을 Worker 가 막음(같은 Tool 첫 번째) | `verify_unplanned_tool_call` | 같은 Tool 이 또 나오면 `UNPLANNED_TOOL` 로 중단 |

재계획하지 않고 바로 끝내는 경우: 다시 해도 같은 결과인 실패(대상 없음·잘못된 입력 등)는 안내하고 멈추고, `NO_RESULT` 인데 검색어 변형이 더 없으면 사용자에게 되묻는다.

실행 한도: Tool 호출 12회, 실행 45초, LLM 25초, 메시지 1000자, 같은 세션 동시 실행 1(409), 서버 전체 4(503). 사용자가 취소할 수 있다.

## 3. Planner · Worker · 로깅 Agent (F3021)

세 Agent 모두 LLM 을 쓸 수 있지만, **규칙으로 판단할 수 있으면 부르지 않는다.** 조건은 코드(`schemas.LLM_POLICY`)에 정의돼 있다.

| Agent | LLM 을 호출하는 조건 | 호출하지 않는 조건 |
|---|---|---|
| Planner | `analyze`: 자연어 요청에서 조건 추출(규칙으로 불가). `explain`: 판정 뒤 보조 설명(선택, **기본 꺼짐**) | 작업 목록 생성·재계획·판정(규칙) |
| Worker | `worker_decide`: 실패 코드가 `NO_RESULT`/`NOT_FOUND`/`BAD_ARGUMENT` 이고, 고칠 수 있는 인자(`free`)가 있고, 같은 Tool 재시도가 2회 미만일 때만 | 정상 경로, `UPSTREAM`(치명적 실패), 필수 인자 누락, `AMBIGUOUS`(사용자에게 되묻는다), 고정 인자 |
| 로깅 Agent | `diagnose`: 규칙이 **이상으로 판정한 실행에만** | 이벤트 수집·저장, 이상 판정, 정상·판정 불가 실행 |

### Worker 의 판단

LLM 의 답은 **제안**이다. `retry`(검색어만, 같은 Tool, 이미 시도한 값과 달라야 하고 100자 이하), `skip`(선택 작업에서만), `replan`(Planner 에게 계획 변경 요청) 중 하나이며, 고정 인자를 바꾸려 하거나 규격을 어기면 거부하고 `agent.guard`(`fixed_arg_change`)를 남긴다. 검색어를 LLM 이 고친 경우에는 결과가 하나뿐이어도 **제목이 정확히 일치해야** 확정한다(아니면 사용자에게 묻는다). 스스로 풀지 못한 실패는 사유와 함께 Planner 에게 보내고(`replan_request`), Planner 는 `planner.receive` 로 재계획·되묻기·중단을 정한다.

### Agent 사이의 메시지 (`agent.msg` 이벤트)

| 보내는 쪽 → 받는 쪽 | kind | 내용 |
|---|---|---|
| planner → worker | `task_list` | `tasks:[{id, tool, fixed, free}]` (인자 값은 남기지 않는다) |
| worker → planner | `task_results` | `results:[{id, status, code, retries, decision}]` |
| worker → planner | `replan_request` | `{task, code}` (Worker 가 풀지 못한 실패) |
| logger → planner | `verification` | `{status, rules}` |

Worker 의 LLM 판단은 `agent.worker.decision`(행동·반영 여부·이유·바꾼 인자 이름), Planner 의 의도 분류는 `agent.analyze`(의도·**이유**·버린 값)로 남는다.

### 로깅 Agent: 검증과 진단

- **수집**: `EventBus` → `LoggingAgent`(SQLite). LLM 을 호출하지 않고, 저장에 실패해도 대화는 정상 동작한다. 구독을 해제해도 메인 Agent 는 동작한다(근거 이벤트가 없으니 검증이 "판정 불가"가 된다).
- **검증(규칙)**: 이 실행의 이벤트(`run_id`)만 읽는다. 같은 Tool·같은 입력 3번 이상, 재계획 3번 이상, 계획에 없던 Tool 호출을 찾는다. 계획 이벤트가 없으면 "이상 없음"이 아니라 `not_evaluable`("판정 불가")이다. 결과(`inspection`)는 Planner 가 그대로 참조하고, 실행 상태 API 로도 나간다.
- **재구성**: `verify` 노드가 이상을 찾으면(재계획 상한 전이면) Planner 가 작업 목록을 다시 구성해 본다(`agent.msg` kind=`rebuild`, `changed`). **구성한 목록이 남은 작업과 같으면 재계획하지 않는다** — 같은 계획을 반복하지 않고 카운터도 쓰지 않는다. 다르면 재계획한다. verify 는 execute 가 끝난 뒤에 돌아서 남은 작업은 항상 `get_dawn` 같은 판정 쪽 작업뿐이므로, 실제 실행에서 재구성이 목록을 바꾸는 경우는 지금은 없다(바꾼 결과를 주입한 테스트로 경로만 검증).
- **진단(LLM)**: 실행이 끝난 뒤 이상일 때만 `diagnose` 를 부른다(원인을 3문장 이내로). 입력은 도구 이름·코드·횟수·재계획 이유뿐이고 사용자 문장·작품 이름은 보내지 않는다. 결과는 `diagnosis`(실행 상태)와 `agent.diagnosis` 이벤트로 **판정과 분리해서** 저장하며 경고 수에 섞지 않는다. 진단이 실패해도 판정과 로그는 그대로다.

## 4. 메인 Agent 와 로깅 Agent 의 이벤트 흐름

`events.current_run` 컨텍스트 덕분에 실행 중 발행되는 **모든** 이벤트(Tool·외부 API·LLM 호출 포함)에 `run_id` 가 붙는다.

`agent.run.start/end` · `agent.step.start/end` · `agent.analyze` · `agent.plan`(작업 요약) · `agent.msg` · `agent.worker.decision` · `agent.replan`(번호·이유·Tool) · `agent.reuse` · `agent.guard`(`unplanned_tool` · `duplicate_call` · `tool_budget` · `replan_limit` · `fixed_arg_change`) · `agent.verify` · `agent.diagnosis` · `agent.error` · `llm.call`(목적·소속 Agent·소요·성공·토큰) · `tool.call/result` · `api.request`.

`agent.msg` 의 kind: `task_list` · `task_results` · `replan_request` · `verification` · `rebuild`.

프롬프트·응답 본문·메시지 원문·키는 기록하지 않는다(`events.redact`). System Monitor 는 같은 이벤트를 집계해 Agent 요약·이상 징후(`origin`: external_api / agent / llm)·진단 목록을 보여 준다.

## 5. 대화 맥락(Memory)

| 항목 | 보관 | 범위 | 갱신 |
|---|---|---|---|
| 확정 조건(작품·도시 이름, 시즌, 회차, 날짜, 시작 시각) | **SQLite**(`agent_context`) + 메모리 | (소유자, 세션) | 실행이 성공할 때마다 저장. 실패한 실행은 바꾸지 않는다. 읽을 때 `sanitize_conditions` 로 다시 검증 |
| 해석 결과(`resolved`: 작품 id·도시 좌표·러닝타임) | 메모리만 | 〃 | 재시작하면 사라지고 Tool 로 다시 확인한다 |
| 대화 기록(메시지·카드) | 메모리만 | 〃 | 최근 20턴, 세션 100개 초과 시 오래된 것부터 |

- **갱신 규칙**: 바뀐 조건만 덮어쓴다. 작품이 바뀌면 시즌·회차를, 시즌이 바뀌면 회차를, 도시가 바뀌면 좌표를 버린다. 실행 불가 의도(인사·범위 밖)에서 뽑힌 값은 조건으로 쓰지 않는다.
- **만료·삭제**: 마지막 사용 후 7일(`DAWNBREAK_CONTEXT_TTL_HOURS`, 기본 168) 지나면 서버를 시작할 때와 저장할 때 삭제하고, 읽을 때는 만료된 것을 무시한다. `DELETE /api/chat/history` 는 즉시 삭제한다.
- **저장하지 않는 것**: 메시지 원문, Tool 응답, LLM 응답, 키. 전체 대화의 영구 보관은 하지 않는다.

## 6. 안전 장치

- **판정 불변**: LLM 은 판정을 바꿀 수 없다. `judgement_hash` 로 JUDGE 이후 변경을 감지하고, 일정 충돌(`schedule`)은 판정과 **별도 필드**다.
- **근거 인용**: 조건 슬롯마다 메시지에서 그대로 인용한 구절이 있어야 하고, 아니면 버린다. 상대 날짜(내일·모레)와 요일은 코드가 다시 계산한다. 시각·시즌·회차는 형식·범위를 검증한다.
- **프롬프트 인젝션**: 메시지·Tool 결과·LLM 출력을 모두 데이터로 취급한다. 제어 문자 제거·길이 제한(`clean`), 허용 목록 밖 Tool 차단, 입력 검증, 반복·예산 한도로 막는다.
- **오류 노출 금지**: 내부 예외 문구는 응답·로그에 올리지 않고 유형만 남긴다. 사용자에게는 정해진 안내 문장만 나간다.
- **분리**: LLM 이 없거나 실패해도 Raid 설정·판정·저장·일정 기능은 영향이 없다(`/api/chat` 만 비활성).

## 7. 구조 전환 스위치

`DAWNBREAK_WORKER_LLM=0`(Worker LLM 끔), `DAWNBREAK_VERIFIER=0`(실행 중 검증·재구성 끔), `DAWNBREAK_EXPLAIN=1`(보조 설명 켬). 두 스위치를 끈 상태가 Phase 7 구조이고, VERIFICATION.md 의 전후 비교에 쓴다.

## 8. 응답 시간

정상 경로(실제 GMS·실제 외부 API, 각 5회 중앙값): 순차 실행 8.17초 → 병렬 묶음 6.23초(EXECUTE 5.7초 → 3.6초). 남은 시간은 ANALYZE(LLM) 약 2.1초, 외부 API 직렬 호출(작품 체인 약 3.5초), 판정 약 0.5초다. 같은 Tool 결과는 실행 안에서 재사용하고(`ctx.cache`), 서버 HTTP 캐시(10분)와 확인된 좌표 재사용으로 Photon 호출을 줄인다. 병렬화로 작품 조회가 실패해도 도시 조회가 이미 끝나 있을 수 있는데(`resolved` 에 남아 재계획에서 재사용), 작품이 모호해 되묻는 경우에는 도시 조회 1회가 쓸모없어진다(캐시됨).

## 9. 제약 불충족 재계획 (F3009)

재계획에는 두 종류가 있고 원인이 다르게 기록된다.

| 구분 | 트리거 | 이벤트 | 하는 일 |
|---|---|---|---|
| Tool 실패 | Tool 이 UPSTREAM·NO_RESULT 등으로 실패 | `agent.replan` reason=`upstream_error`·`no_result_next_query` | 같은 계획을 다시 실행(검색어 변형 등) |
| **제약 불충족** | JUDGE 가 FAILED(Sunrise Breach) 확인 | `agent.constraint` → `agent.replan` reason=`constraint_unsatisfied` | 대안 탐색 계획(PLAN #2)으로 후보 생성·재판정 |

**사용자가 고정한 조건과 조정 가능한 조건**
- 불변: 작품·시즌, 도시(시간대), 날짜, 제약 규칙(일출 전 종료).
- 조정 가능: ① 시작 시각(같은 날짜 안에서 앞당기는 방향만) ② 회차 범위(고른 회차의 앞부분만 남기는 방향만).
- 잠금: 메시지에 잠금 표현(반드시·꼭·무조건·절대·고정 등)이 시작 시각·회차 표현 가까이(같은 구절, 14자 이내)에 있으면 코드가 `locked` 로 기록하고 그 변수는 탐색하지 않는다. LLM 이 정하지 않는다(실제 GMS 에서 `locked` 프롬프트가 근거 인용을 흐트러뜨려 제거했다).
- 날짜 변경은 탐색하지 않는다: 허용 근거가 없고, 마감이 ‘시작 이후 첫 일출’이라 밤의 길이가 거의 같아 대안이 되지 못한다. 탐색 범위에 ‘제외’로 기록한다.

**흐름**: `PLAN #1 → EXECUTE #1 → JUDGE #1(CONSTRAINT_UNSATISFIED) → REPLAN #1/3 → PLAN #2(대안 탐색·재판정) → JUDGE #2(대안 검증) → RESPOND`.
- 후보는 결정론적으로 만든다(5분 격자, 고정 순서). 모든 후보를 `judge.py` 로 걸러낸 뒤 다시 판정한다. **일출 기준이 원안과 같으면 get_dawn 결과를 재사용하고(Tool 호출 없음), 달라지면 다시 조회한다.** 같은 기준의 조건(`alternatives.same_sunrise_basis`): 회차만 줄이는 후보(시작 동일), 또는 원안의 시작과 마감 일출이 같은 날짜(새벽 시작)여서 [00:00, 일출) 전체가 밤인 경우의 앞당긴 시작. 시작이 전날 저녁이면(앞당긴 시각이 낮일 수 있어 경고가 달라짐) 또는 일광절약 전환(오프셋 변화·겹침·공백)에 걸리면 get_dawn 을 다시 조회한다. 후보는 같은 날짜 00:00 아래로 내려가지 않는다(자정을 거슬러 넘지 않음).
- 대안 탐색은 실행당 1회(`alt_done`)라 같은 대안을 반복하지 않는다. 재계획 상한 3회는 그대로이며, Tool 실패로 소진한 뒤 제약이 확인되면 대안을 탐색하지 않고 사유(`replan_limit`)와 원안 판정을 응답한다. Tool 예산 12회를 넘기면 해당 후보는 ‘검증하지 못함’으로 제외한다.
- 원안 판정(`judgement`, 해시)과 대화 조건은 바뀌지 않는다. 대안은 카드의 제안일 뿐이고 사용자가 고르면(`apply_text`) 다음 요청에서 바뀐 조건만 ANALYZE 가 뽑는다.
- 기록: 사용자 문장 없이 후보 종류·판정·탐색 범위·채택 여부(항상 0)만 `run.timeline`·이벤트에 남긴다.

## 10. 후속 질문과 대화 맥락
ANALYZE 는 현재 메시지와 함께 **저장소에서 다시 검증된 이전 조건**(`analyzer.context_view`)을 받는다. 이전 조건이 있으면 ‘그럼 02:00에 시작하면?’ 같은 짧은 말도 plan_raid 로 분류하고 바뀐 조건만 채운다. 근거 인용 검증은 여전히 현재 메시지 기준이라 LLM 이 이전 값을 다시 채우거나 지어낼 수 없다. 이전 조건이 없으면 말한 조건만 받고 부족한 것은 되묻는다. 지원하지 않는 의도의 슬롯 폐기 정책, 작품이 바뀌면 시즌·회차를 버리는 병합 규칙은 그대로다. ‘2시’처럼 오전/오후가 모호한 시각은 고르지 않고 되묻는다(`ambiguous_12h`).
