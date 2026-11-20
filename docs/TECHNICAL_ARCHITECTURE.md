# TECHNICAL_ARCHITECTURE — 기술 구조 (Phase 별 기록)

> **읽는 법**: §1~§14 는 해당 Phase 시점의 설계·결과 기록이라 이후 단계에서 바뀐 부분이 있다(최신 구조는 §15~§18). 최종 코드 기준의 Agent 설계는 [AGENT_DESIGN.md](AGENT_DESIGN.md), 요구사항 충족 현황은 [REQUIREMENTS.md](REQUIREMENTS.md)를 본다.

## 1. 백엔드 선택
| 기준 | ① 프론트 직접 | ② 서버리스 | ③ FastAPI |
|---|---|---|---|
| 요구사항 적합 | ✕ | △ | ○ |
| 개발 복잡도 | ○ | △ | △ (기존 코드 있음) |
| 보안(LLM 키) | ✕ | ○ | ○ |
| 배포 편의 | ○ | ○ | △ |
| 저장 필요(Raid·로그) | ✕ | ✕ | ○ SQLite |
| 유지보수 | △ | △ | ○ |
| 확장성 | ✕ | ○ | ○ |

**추천: ③ FastAPI + Vue SPA + SQLite.** PDF가 FastAPI(F3017), 파일 분리(NF3006), 수정 불가한 로그(F3014), LLM 키 보호(NF3001)를 필수로 요구한다. 서버리스는 SQLite·인프로세스 EventBus·LangGraph 상태와 맞지 않고 콜드스타트가 NF3005에 불리하다. 데이터 흐름은 `브라우저 → FastAPI → Tool → 외부 API` 단방향.

## 2. 기술 스택
- Frontend: Vue 3 (`<script setup>`), Vite, Vue Router, 순수 JavaScript + CSS(커스텀 프로퍼티). TypeScript·Tailwind 미도입.
- 상태: composable(`ref/reactive`)로 시작. Pinia는 필요가 확인될 때만 승인 후 추가.
- Backend: Python, FastAPI, Pydantic, SQLite(`sqlite3`), requests(기존), LangGraph/LangChain(PDF 지정 버전).
- 폰트: Pretendard / Space Grotesk / JetBrains Mono — 로컬 파일(self-host) 또는 CDN 중 택1(승인 필요), 폴백 지정.

## 3. 디렉터리 구조
```
dawnbreak/
├─ docs/
├─ public/assets/                (기존, 이동하지 않음 — vite.config.js의 publicDir: '../public')
├─ frontend/
│  ├─ index.html  package.json  vite.config.js     (Vite dev proxy: /api → :8000)
│  └─ src/
│  ├─ main.js  App.vue
│  ├─ router/index.js
│  ├─ views/        IntroView  RaidSetupView  RaidAnalysisView  RaidsView  MissionLogView  SystemMonitorView
│  ├─ components/
│  │  ├─ ui/        Panel  Button  StatusBadge  Loading  EmptyState  ErrorNotice
│  │  └─ raid/      ShowSearch  EpisodePicker  RaidSummary  VerdictCard  AgentTimeline  ChatPanel
│  ├─ services/     http.js  chatApi.js  raidApi.js  logApi.js  monitorApi.js  intelApi.js
│  ├─ composables/  useChat  useRaids  useMissionLog  useMonitor
│  ├─ utils/        time.js(포맷만)  format.js
│  └─ styles/       tokens.css  base.css  panels.css
└─ backend/
   ├─ app/
   │  ├─ main.py  schemas.py  store.py(SQLite)  events.py  logging_agent.py
   │  ├─ tools.py(기존)  agent.py  judge.py(시간·판정 순수 함수)  clock.py  http_client.py
   │  └─ api/  chat.py  raids.py  logs.py  intel.py  monitor.py
   ├─ tests/
   ├─ requirements.txt  .env.example
```
기존 `tools.py`는 당장 쪼개지 않는다(Agent/Tool 파일 분리 요건은 이미 충족). 필요 시 이후 단계에서 분할.

## 4. 화면 / 컴포넌트
| 화면 | 역할 | PDF 대응 |
|---|---|---|
| Intro | 로고·진입 (intro-scene) | — |
| Raid Setup | Commander 대화 + 작품·에피소드 선택 | 대화 화면 (F3018) |
| Raid Analysis | 판정(Raid Cleared / Sunrise Breach), 근거, 실행 단계 타임라인 | F3011, F3019 |
| Raids | 저장된 Raid 목록·수정·삭제, 겹침 알림 | 계획 관리 화면 (F3015·16) |
| Mission Log | 세션별 로그 목록·상세·삭제 | F3014 |
| System Monitor | API 가용성, 응답 시간, 오류 수 | CLAUDE.md §10 |

## 5. API (요청·응답은 Pydantic으로 정의)
| 메서드 | 경로 | 용도 |
|---|---|---|
| POST | `/api/chat` | 대화 요청 → 답변 + 실행 단계·Tool 이력 + session_id |
| GET | `/api/intel/shows?q=` · `/api/intel/shows/{id}/episodes` | 작품·에피소드 조회 (Tool 경유) |
| GET/POST | `/api/raids` | 목록 / 저장 (겹침 시 저장 + `overlaps` 반환) |
| GET/PUT/DELETE | `/api/raids/{id}` | 상세 / 수정 / 삭제 |
| GET | `/api/logs` · `/api/logs/{session_id}` | 목록 / 상세 |
| DELETE | `/api/logs/{session_id}` | 삭제 (**PUT/PATCH 없음**) |
| GET | `/api/monitor` | API별 지표 |

## 6. 데이터 모델
```
Raid: id, title, show_id, episodes[{season, number, name, runtime_min|null}],
      area, lat, lon, tz(IANA), start_at(UTC ISO), sunrise_at(UTC ISO),
      total_runtime_min, finish_at(UTC ISO), buffer_min, verdict, created_at, updated_at
EventLog: id, session_id, request_id, ts(UTC), level(INFO|WARN|ERROR), source, event, message, duration_ms, payload(JSON)
ApiMetric(집계): source, request_count, error_count, last_success_at, last_status, avg/p95 duration  ← EventLog에서 파생
```
Raid의 `verdict`는 판정 시점의 스냅샷이며, 수정 시 재계산한다.

## 7. 시간·타임존 규칙
- 저장은 **UTC 순간(instant) + IANA 시간대 이름**. 문자열 `"05:30"` 비교 금지.
- 입력의 로컬 시각 → `zoneinfo`로 변환. DST 공백(존재하지 않는 시각)·중복(모호한 시각)은 명시 오류/`fold` 정책으로 처리.
- 일출은 Sunrise-Sunset **v2**(`tzid` + 오프셋 ISO)로 조회. 마감 = **start_at 이후 첫 일출**(해당 로컬 날짜와 다음 날 일출 둘을 `date_start/date_end`로 한 번에 조회해 선택). 12시 기준 분기 제거.
- 시간대는 v2 응답의 `tzid`를 사용(근사 `경도/15` 폐기). `sun_status`가 `normal`이 아니면 판정 불가.
- 판정: `buffer = sunrise_at − finish_at`. `FAILED: buffer<0`, `CAUTION: 0≤buffer<30분(제안값)`, `SUCCESS: ≥30분`. 시작 시각이 없으면 `latest_start = sunrise_at − total_runtime` 제시.
- 시작이 같은 날 일출 이후 낮 시간대면 `DAYTIME_START` 경고(제안).
- 계산은 `judge.py` 순수 함수 한 곳에만 둔다(프론트에 복제하지 않음).

## 8. 에러 처리
- Tool은 예외를 던지지 않고 `ok | error(code,message)`. 코드: `BAD_ARGUMENT, NO_RESULT, NO_RUNTIME, AMBIGUOUS, UPSTREAM, NOT_FOUND, MISSING_KEY`.
- API 하나가 실패해도 나머지 기능 유지(날씨 실패 → 날씨 패널만 비활성, 일출 실패 → 판정 불가 표시).
- HTTP 응답·화면에는 사용자용 메시지만. 상세는 Mission Log에만.
- 모든 화면에 로딩/빈/오류/성공 상태 제공. 재계획 상한 3회, 같은 인자 재시도는 즉시 중단.

## 9. 로그·모니터링
- `EventBus.publish`로 단계 진입/종료, Tool 호출·응답·소요시간, LLM 판단을 발행. 구독자 0명이어도 Agent 정상 동작.
- `LoggingAgent`(구독자)가 LLM 없이 SQLite에 즉시 저장. 저장 실패는 삼키고 대화는 계속.
- `http_client`에서 호출마다 `api.request` 이벤트(상태 코드, 소요시간)를 발행 → System Monitor가 집계. 느린 응답(임계값 제안: 3초)·연속 실패는 WARN/ERROR.
- 이상 징후(F3020 채택 시): 규칙으로 판정, 근거 없으면 "판정 불가", 이상일 때만 LLM 진단.

## 10. 테스트 전략
- pytest: `judge.py`(자정 넘김, DST, 일출 이후 시작, 빈 선택, runtime null), Tool 정상/실패(`set_http`로 가짜 HTTP 주입 — 이미 구조 있음), 로그 API에 PUT이 없음(405), Raid 겹침.
- 실 API 계약 테스트는 별도 마커로 분리(기본 실행 제외).
- 프론트: 순수 유틸 단위 테스트(Vitest 도입은 승인 필요), 핵심 흐름은 Playwright 스모크.
- 반응형(데스크톱/태블릿/모바일)과 reduced-motion은 수동 점검 체크리스트.

## 11. 배포 전략
- 개발: Vite dev server + `uvicorn`, Vite proxy로 CORS 불필요.
- 제출: README의 로컬 실행 절차(PDF 제출물). `.env.example`만 포함, 키 제외.
- 운영 필요 시: `vite build` 산출물을 FastAPI가 정적 서빙(서비스 1개) 또는 프론트 정적 호스팅 + 백엔드 별도. 이 선택은 요구가 생길 때 결정.

## 12. 미결 사항
Python 3.14와 PDF 지정 라이브러리 버전 호환(**확인됨**: 지정 버전 설치·import·테스트 통과), 폰트 소스(**자체 호스팅으로 결정, 적용됨**), Pinia/Vitest 도입 여부, CAUTION 임계값(30분 적용), 낮 시작 처리(`DAYTIME_START` 경고로 적용), 심화 과제 선택은 DEVELOPMENT_PLAN의 승인 항목 참고.

## 13. Phase 4 구현 결과 (이 문서의 설계 대비 변경)

**구현한 것**: `judge.py`, Sunrise-Sunset v2 전환, `tools.py`(상세·시즌 Tool 추가, 날씨 필드 확장), `events.py`(EventBus), `logging_agent.py`(SQLite, `data/dawnbreak.db`), `http_client.py`(10분 캐시 + `api.request` 이벤트), FastAPI 라우트, 프론트 서비스 계층과 `useRaidJudge`, 폰트 자체 호스팅.

**설계와 달라진 점**
| 항목 | 설계 | 구현 | 이유 |
|---|---|---|---|
| Raid 저장·수정·삭제(F3015·16) | Phase 4 | **Phase 5로 이동** | 이번 요청 범위 밖, 저장 화면과 함께 검증 |
| `/api/monitor` 집계 | Phase 4 | **Phase 6으로 이동** | 지표 원재료(`api.request` 이벤트)만 먼저 기록 |
| `/api/chat`, Agent | — | 미구현 | LLM 키 필요(GMS_API_KEY 대기) |
| 시작 시각 입력 | ISO 시각 | 현지 날짜 `date` + `start`(HH:MM) | 사용자가 현지 시각으로 입력, 서버가 v2의 `tzid`로 변환 |
| 시작 시각 없음 | — | 해당 날짜 12:00 이후 첫 일출까지 `latest_start_at`만 역산 | F3008 (시작 시각을 지어내지 않는다) |
| 로그 `session_id` | 요청 헤더 | `X-Session-Id` 헤더(없거나 형식 불량이면 서버가 발급) | 프론트 탭 단위로 Mission Log 묶음 |

**API (구현됨)**: `GET /api/intel/shows?q=` · `/api/intel/shows/{id}` · `/api/intel/shows/{id}/episodes?season=` · `GET /api/dawn` · `GET /api/weather` · `POST /api/raid/judge` · `GET /api/logs` · `GET|DELETE /api/logs/{session_id}` (PUT/PATCH 없음, 405 확인) · `GET /api/health`.

**판정 규칙(확정)**: `buffer = sunrise − finish`. `buffer < 0` FAILED(30초만 넘어도), `0 ≤ buffer < 30분` CAUTION(정확히 0은 아직 가능), `≥ 30분` SUCCESS. 모든 계산은 UTC로 한 뒤 도시 시간대로 되돌린다(ZoneInfo 벽시계 연산은 DST 전환일에 1시간 틀림 — 뉴욕 2026-11-01에서 테스트로 확인). 마감 = 시작 이후 첫 일출(이틀치 조회).

**경고 코드**: `DAYTIME_START`(낮 시작), `START_AMBIGUOUS`(DST로 두 번 오는 시각, 먼저 오는 쪽 사용), `EPISODES_EXCLUDED`(runtime 없는 회차 제외). 존재하지 않는 DST 시각은 `BAD_ARGUMENT`로 거부.

**알려진 한계(shortcut)**: HTTP 캐시는 프로세스 메모리이고 만료 항목을 지우지 않는다. 로깅 DB는 연결 하나를 락으로 공유한다. 둘 다 코드에 주석으로 표시했고, 장기 운영 시 교체한다.

## 14. Phase 5 구현 결과 (화면 + Raid 저장)

**화면**: Command Center(`/`), Intel Database(`/intel`), Raid Setup(`/setup`, `?raid=ID`로 수정), Raid Analysis(`/analysis`, `?raid=ID`), Raids(`/raids`), Mission Log(`/logs`). System Monitor는 Phase 6까지 임시 화면. Raids는 지시 화면 목록에 없었지만 PDF F3016(계획 관리 화면)을 위해 유지했다.

**마감 규칙(명시)**: 마감 = 시작 시각 **이후 첫 일출**. 시작 시각이 일출 후라면 다음 날 일출이다. 낮에 시작하면 `DAYTIME_START` 경고와 함께 다음 날 일출 기준으로 판정한다. 24시간을 넘는 Raid는 첫 일출을 반드시 넘기므로 FAILED다(테스트로 고정).

**시간 모델**: Raid는 `tz`(IANA)와 UTC 순간(`start_utc`, `finish_utc`, epoch 초)을 함께 저장한다. 겹침 판정은 UTC 구간(`a.start < b.finish and b.start < a.finish`)이며 맞닿기만 하면 겹치지 않는다. 화면은 도시의 시각을 항상 도시 `tz`로 포맷한다(브라우저 시간대 아님).

**Raid 데이터 모델 (`raids` 테이블, `data/dawnbreak.db`)**
| 컬럼 | 설명 |
|---|---|
| `id` | 자동 증가 |
| `title`, `show_id`, `area`, `lat`, `lon`, `tz`, `date`, `start` | 사용자가 정한 값과 도시 좌표·IANA 시간대 (`date`·`start`는 현지 시각) |
| `start_utc`, `finish_utc` | 겹침 조회용 UTC epoch 초 |
| `data` (JSON) | `episodes`(받은 그대로, 러닝타임 없음은 null) + `analysis`(저장 시점 판정 스냅샷: 판정, 종료·일출 시각, 여유, 회차별 timeline, 경고) |
| `created_at`, `updated_at` | UTC ISO |

저장·수정 시 서버가 같은 `analyze()`로 판정을 다시 계산한다(클라이언트가 보낸 판정은 받지 않는다). 저장은 겹쳐도 막지 않고 `overlaps`로 알린다.

**API 추가**: `GET /api/places?q=`, `GET /api/sunrise/next?lat&lon`, `GET|POST /api/raids`, `GET|PUT|DELETE /api/raids/{id}`. 판정·일출·날씨 API는 선택 `lat/lon`을 받아 도시를 다시 찾지(Photon) 않는다.

**로그 신뢰 경계 (Phase 5 시점의 서술 — Phase 6 에서 대체됨, §15 참고. 지금은 서버가 소유자 토큰을 검증하고 다른 소유자의 로그·세션은 읽거나 지울 수 없으며 `test_session_security.py` 가 이를 고정한다. 아래는 당시 기록)**: 인증이 없는 단일 사용자(로컬) 앱을 전제로 한다. `X-Session-Id`는 로그를 묶는 꼬리표이지 자격 증명이 아니다. 따라서 (1) 다른 세션 기록을 읽고, (2) 남의 세션 id로 이벤트를 끼워 넣고, (3) 지울 수 있다 — `test_session_id_is_a_label_not_a_credential`가 이 사실을 고정한다. 외부에 공개하려면 서버가 세션을 발급·검증(서명된 쿠키)하고 로그 조회를 그 세션으로 제한해야 한다.

**로그 보관 정책(Phase 5 시점의 제안 — Phase 6 에서 구현됨: 30일·5만 건, `test_retention.py`, §15)**: 실측 이벤트 행은 평균 약 150B. 하루 1,000건이면 약 150KB, 10,000건이면 약 1.5MB(연 약 550MB). 제안: 서버 시작 시 최근 30일 또는 5만 건을 넘는 오래된 세션부터 삭제, 세션 삭제는 사용자가 언제든 가능. 파일 크기 한도(예: 200MB) 초과 시 경고 이벤트. 로그와 Raid가 같은 파일을 쓰므로 정리 작업은 `events` 테이블에만 적용한다.

**데이터 안전**: 테스트는 `DAWNBREAK_DB=:memory:`(conftest)로 실행되고 `test_tests_never_use_the_real_database`가 이를 확인한다. 실행 DB와 분리된 임시 파일로 서버를 띄워 검증했다. 이 프로젝트의 코드는 DB 파일을 삭제하지 않는다.

## 15. Phase 6 구현 결과 (System Monitor · 로그 보관 · 세션 보안 · 초안 안전성 · 프론트 테스트)

### 15.1 System Monitor 데이터 구조 — `GET /api/monitor/summary?hours=1..168` (소유자 토큰 필요)
입력은 `api.request` 이벤트(**실제로 나간 외부 호출**, 서버 캐시 적중은 이벤트가 없어 제외)뿐이다. 추정값은 만들지 않는다.
```
{ generated_at, window{hours,since,until}, overall: ok|warning|critical|insufficient,
  totals{requests,failures},
  apis[{ source, state: healthy|degraded|down|insufficient, reasons[], requests, success, failures, unavailable,
         success_rate, failure_rate, status_codes{"200":n,...}, avg_ms, p95_ms, last_success_at, last_failure_at,
         series[{hour_start,requests,failures}] }],
  hourly[{hour_start,requests,failures}], recent_errors[{ts,source,status,category,duration_ms,message}],
  anomalies[{rule,severity: info|warn|critical,source,message,evidence}],
  not_evaluable[{rule,label,reason}], diagnosis{available,reason},
  retention{max_age_days,max_events,events,oldest_at,newest_at,last_prune}, definitions{...} }
```
**판정 규칙(`monitor.py` 상수)**: 성공 = 상태 < 400. 사용 불가 = 429·5xx·598(시간 초과)·599(연결 실패). 4xx(429 제외)는 "요청 오류"로 실패율에는 들어가지만 API 장애로 세지 않는다. **표본 5건 미만이면 `insufficient`** — 상태를 단정하지 않고 p95도 계산하지 않는다. `down`: 최근 3건 연속 사용 불가 또는 사용 불가 비율 ≥ 50%. `degraded`: 사용 불가 비율 ≥ 10% 또는 p95 ≥ 3000ms. p95는 nearest-rank. 시간대별 버킷은 UTC 정시 기준이고 화면이 브라우저 시간대로 표시한다.
**이상 징후**: `slow_response`, `failure_spike`, `repeated_failures`, `repeated_tool_call`(F3020 규칙 ①, **한 요청 안에서만** 센다 — 판정 API는 요청마다 같은 입력으로 `get_dawn`을 부르는 것이 정상), `missing_runtime`. F3020 규칙 ②재계획 과다·③계획에 없던 Tool 호출은 Agent 이벤트가 없어 **`not_evaluable`(판정 불가)**로 돌려주며 "이상 없음"으로 표시하지 않는다. LLM 진단은 미연결(`diagnosis.available=false`).

### 15.2 세션 보안 설계
**위협 모델**: 같은 브라우저를 쓰는 사용자(소유자)가 지키려는 대상이고, 막으려는 것은 (a) 다른 웹사이트가 브라우저를 통해 API를 호출하는 CSRF, (b) 다른 소유자의 로그 조회·삭제, (c) 남의 세션 id를 도용한 기록 삽입이다.
- **소유자(owner)**: 서버가 비밀 토큰을 한 번 발급(`POST /api/session`)한다. 서버에는 SHA-256 해시만 저장. 브라우저는 `localStorage`(`dawnbreak.owner`)에 보관하고 `X-Owner-Token` 헤더로 보낸다 — 쿠키가 아니라서 다른 사이트의 요청에 자동으로 붙지 않는다(CSRF 방어).
- **세션(session)**: 소유자가 연 탭. id는 서버가 발급(`s-` + 10자리 16진수)하고 소유자에 묶인다. 브라우저는 `sessionStorage`(`dawnbreak.session`)에 보관한다(**기존 sessionStorage 방식과 호환** — 새로고침은 같은 세션을 이어 쓰고, 새 탭은 같은 소유자로 새 세션을 받는다). 클라이언트가 만든 id는 인정하지 않는다.
- **미들웨어 검증**: `X-Owner-Token`이 유효하고 `X-Session-Id`를 그 소유자가 가졌을 때만 그 세션으로 기록한다. 그 밖(위조·남의 세션)은 새 id로 바꿔 기록한다(토큰 없음 → `anon-…`, 소유자 없는 기록은 어떤 소유자에게도 보이지 않음).
- **접근 제어**: `/api/logs*`는 소유자 범위. 다른 소유자의 세션은 **404**로 보인다(존재 여부 비공개). `/api/raids*`·`/api/monitor/*`는 유효한 소유자 토큰 필요(없으면 401). Raid는 소유자별로 나누지 않는 단일 사용자 데이터. 공개 API(`/api/intel`, `/api/places`, `/api/dawn`, `/api/weather`, `/api/raid/judge`, `/api/health`)는 토큰 없이 동작한다(개인 데이터 없음).
- **복구**: 서버가 토큰을 모르면(DB 초기화 등) 새 소유자를 발급하거나, 401이면 저장값을 버리고 **한 번만** 재발급·재시도한다.
- **마이그레이션**: 이전 버전 DB(`events`에 `owner_id` 없음)는 열을 추가해 이어 쓴다(기록 삭제 없음). Phase 5까지 클라이언트가 만든 id의 옛 기록은 소유자가 없어 API로 보이지 않는다(정리 대상일 뿐).
- **자격 증명 마스킹**: 이벤트 발행 시 키·토큰·`Authorization`·비밀번호 계열 키와 `Bearer …`·`sk-…` 모양의 값을 `[REDACTED]`로 가린다. 소유자 토큰은 로그에 남지 않는다(테스트로 확인).

**한계 (로컬 단일 사용자 전제)**: 인증 수단이 없으므로 **같은 PC의 다른 프로세스(`curl` 등)는 스스로 소유자를 발급받을 수 있다.** 즉 이 설계는 다른 웹사이트와 다른 소유자를 막을 뿐 로컬 악성코드는 막지 못한다. 소유자 토큰은 `localStorage`에 있어 XSS가 생기면 노출될 수 있다(현재 사용자 입력을 HTML로 렌더링하지 않음). `POST /api/session`에는 속도 제한이 없다. 서버는 기본적으로 `127.0.0.1`에만 열어 두어야 한다.
**공개 배포 시 추가로 필요한 것**: (1) 계정 로그인(OIDC 등)과 서버 측 세션·소유자 매핑, 소유자 발급을 로그인에 묶기, (2) HTTPS와 `HttpOnly`·`SameSite` 쿠키 또는 짧은 수명의 토큰, (3) `Host` 헤더 검증(DNS 리바인딩 방지)과 CORS 허용 목록, (4) `POST /api/session` 속도 제한·소유자 수 상한, (5) Raid 소유자별 분리, (6) 공개 API의 호출량 제한(외부 API 한도 보호), (7) 감사 로그와 비밀 관리(GMS 키 등).

### 15.3 로그 보관 정책
기본 **30일·50,000건**, 환경 변수 `DAWNBREAK_LOG_RETENTION_DAYS`(≥1), `DAWNBREAK_LOG_MAX_EVENTS`(≥100)로 변경(잘못된 값은 무시하고 기본값). 서버 시작 시 한 번, 이후 500건을 쓸 때마다 정리한다. 기간을 넘긴 이벤트를 먼저 지우고(정확히 30일 된 것은 보존), 그래도 건수가 넘으면 **가장 오래된 이벤트부터** 지운다. `events` 테이블에만 적용 — **Raid 데이터는 정리 대상이 아니며**, 코드는 DB 파일을 삭제하지 않는다. 세션의 앞부분만 지워질 수 있다. 정리 결과는 `retention.last_prune`과 Monitor 화면에 표시된다. 실측 행당 평균 약 150B.

### 15.4 Raid 초안 상태 기계
`draft.raidId`가 모드를 정한다(`null`=신규, 값=수정). 변경 여부(`dirty`)는 마지막으로 불러오거나 저장한 값과 비교한다.
- 새 Raid 시작(Command Center·Raids·Intel 진입점)은 항상 초안을 초기화한다.
- 수정 모드는 **Setup/Analysis 밖으로 나가면 버려진다**(변경이 있으면 확인). 그래서 메뉴로 들어온 `/setup`은 수정 상태를 이어받지 않는다. 신규 모드 초안은 메모리에 유지된다.
- 수정 저장은 **2단계 확인(덮어쓰기)**. "새 Raid로 저장"은 기존 Raid를 두고 새로 만든다(실패하면 원래 대상으로 복귀). 저장 후 **주소(`?raid=`)를 현재 수정 대상에 맞춘다**.
- 새로고침·탭 닫기: 저장하지 않은 작업이 있을 때만 브라우저 경고. `?raid=ID`로 열면 저장된 값으로 다시 시작한다.

### 15.5 테스트 전략 (모킹과 실제의 구분)
- **백엔드 pytest 168개**: 녹화한 실제 API 응답 fixture + 가짜 HTTP, 메모리/임시 DB.
- **프론트 Vitest 125개 (모킹)**: `vitest run` — 서비스 계층을 모킹. 실제 네트워크·DB를 쓰지 않는다.
- **프론트 라이브 10개 (실제)**: `npm run test:live` — 임시 DB로 띄운 실제 백엔드와 실제 외부 API. 모킹 테스트와 설정·폴더가 분리되어 있다.

### 15.6 LLM/Agent 범위 제안 (Phase 7, 이번 단계에서는 구현하지 않음)
**현재 미충족(PDF)**: F3005 요청 분석, F3006 계획 수립, F3007 Tool 호출·통합(Agent 경유), F3009 재계획, F3010 대화 맥락, F3011 최종 응답, **F3018 대화 화면**, F3019 실행 단계 표시(Agent 단계), 심화 F3021·F3022·F3023. F3008(제약 판단)은 `judge.py`로 구현되어 있고 F3012~F3014(이벤트·로깅)는 Tool·API·Raid 이벤트까지 구현(Agent 단계 이벤트는 없음). F3020은 규칙 ①과 운영 이상 징후만 구현.
**제안 구조**: LangGraph `analyze → plan → execute → judge → respond`. LLM(GMS, `ChatOpenAI` `base_url`)은 **분석(F3005)과 최종 응답(F3011)에만** 쓰고, 판정은 `judge.py`가 한다(코드가 계산). 재계획은 규칙(상한 3회, 같은 인자 재시도 금지, 이미 받은 Tool 결과 재사용)으로 하고 LLM은 "인자를 고칠 여지가 있는 실패"에서만 부른다. `/api/chat`은 독립 엔드포인트이며 LLM이 실패해도 Raid 설정·판정·저장은 영향이 없다. 키는 `backend/.env`(`GMS_API_KEY`, `GMS_BASE_URL`, `GMS_MODEL`)에서만 읽고 프론트에 노출하지 않으며 이벤트 마스킹이 이미 적용되어 있다. 테스트는 가짜 LLM(수업 자료의 `fake_plan`·`fake_answer` 패턴)을 기본으로 하고 실제 호출 테스트는 분리한다. Agent가 `agent.*` 이벤트를 발행하면 Monitor의 "판정 불가" 두 규칙을 평가할 수 있게 된다.
**분할**: Phase 7 = Agent 코어 + 이벤트 + `/api/chat` + 대화 화면(F3005~F3011, F3018, F3019). Phase 8 = 심화(F3021 Planner/Worker·비교, LLM 진단, F3023) + 제출 문서(README·Tool 정의서·요구사항 표·실행 로그 샘플).

## 16. Phase 7 구현 결과 (LangGraph Agent · Commander Console)

**원칙**: 판정은 기존 `judge.py` 가 하고, LLM 은 ANALYZE(조건 추출)와 RESPOND(선택적 보조 설명)에만 쓴다. PLAN·EXECUTE·JUDGE 는 규칙 기반이다. LangGraph 는 순서·분기(상태 기계)만 맡는다.

```
analyze → plan → execute → judge → respond
             ↑        │        │
             └─ replan ←───────┘   (복구 가능한 실패일 때만, 최대 3번)
```

- **재계획 의미**: 최초 계획은 세지 않는다. 복구 가능한 실패(UPSTREAM, 다른 검색어로 재시도 가능한 NO_RESULT)마다 1 증가. 카운터가 3 인 상태에서 또 실패하면 `REPLAN_LIMIT`. 계획은 최대 4번, 같은 Tool 은 최대 4번.
- **안전 한도**: Tool 호출 12회, 실행 45초, LLM 25초, 메시지 1000자, 세션당 동시 실행 1(409), 전체 동시 4(503). 계획에 없는 Tool(`UnplannedTool`)·같은 입력 5번째 호출·예산 초과는 호출 관문(`executor.call_tool`)에서 차단.
- **ANALYZE 검증**: 슬롯마다 메시지에서 그대로 인용한 근거(evidence)가 있어야 하고, 아니면 버린다. 상대 날짜·요일·시각은 코드가 다시 계산해 바로잡거나 버린다. 필수 조건(작품·도시·날짜) 부족, 작품·도시·시즌 모호함은 되묻는다.
- **RESPOND**: 본문은 항상 Tool 결과로 채운 템플릿. LLM 설명은 숫자가 FACTS 안에 있고 링크·내부 코드·반대 판정 용어가 없을 때만 덧붙이며, 실패하면 템플릿만 쓴다. 판정은 해시로 불변 확인.
- **API**: `POST /api/chat`(202, run_id) · `GET/DELETE /api/chat/runs/{id}` · `GET/DELETE /api/chat/history` · `GET /api/chat/graph`. 실제 단계 상태는 폴링으로 읽는다(SSE 불필요). 모든 경로는 서버가 검증한 소유자·세션 범위이고 남의 run 은 404.
- **이벤트**: `current_run` 컨텍스트로 실행 중 모든 이벤트(Tool·외부 API 포함)에 `run_id` 부착. `agent.run.start/end`, `agent.step.start/end`, `agent.analyze/plan/replan/reuse/guard/error`, `llm.call`. 프롬프트·응답 본문·메시지 원문은 기록하지 않는다.
- **Monitor**: F3020 의 재계획 과다·계획 외 Tool 규칙은 Agent 실행 기록이 있을 때만 평가(없으면 "판정 불가"). 이상 징후에 `origin`(external_api / agent / llm)을 붙여 구분.
- **LLM 격리**: `GMS_*` 는 `backend/.env` 에서만 읽고, 없거나 실패하면 대화만 비활성이다(Raid 기능 영향 없음). 기본 테스트는 키를 비우고 FakeLLM 을 쓴다. 실제 GMS 테스트는 `DAWNBREAK_LIVE=1 pytest tests/live`.
- **알려진 한계**: 대화 메모리는 서버 프로세스 메모리(재시작 시 소실). ask_info 는 작품·시즌 정보까지만 답한다. Console 결과를 Raid Setup 초안으로 넘기는 기능은 카드에 `draft` 값만 제공하고 화면 연동은 미구현.

## 17. Phase 8 구현 결과

상세는 [AGENT_DESIGN.md](AGENT_DESIGN.md)(실행 흐름·Planner/Worker/로깅 Agent·메모리), [TOOLS.md](TOOLS.md), [API.md](API.md), [REQUIREMENTS.md](REQUIREMENTS.md), [VERIFICATION.md](VERIFICATION.md).

- **P0 GMS 실패 추적**: 테스트별 JSONL·JUnit 기록(`tests/live`), 케이스별 반복 점검. 120회 중 1회 재현 → 검증 결함(실행 불가 의도의 슬롯이 조건을 오염)으로 확정·수정. Phase 7 의 최초 실패 1건은 당시 기록이 없어 정체 미확인.
- **Console → Setup**: `useRaidDraft.startFromAgent`. 항상 신규 모드로 시작(저장된 Raid 를 덮어쓰지 않음), 에피소드·러닝타임은 Intel 에서 다시 불러오고 하나라도 못 찾으면 실패, 기존 변경이 있으면 확인. 판정은 Setup 에서 서버가 다시 계산.
- **F3021**: `planner.py`(작업 목록·재계획), `worker.py`(Tool 실행·조건부 LLM 판단·고정 인자 보호), `inspector.py`(로깅 Agent 검증), `graph.py` 의 `verify` 노드. 구조 전환 스위치 `DAWNBREAK_WORKER_LLM`, `DAWNBREAK_VERIFIER`.
- **F3020 진단**: 실행 종료 시 규칙 판정 → 이상일 때만 LLM 진단, 판정과 분리 저장.
- **대화 맥락**: 검증된 조건만 SQLite(`agent_context`) 에 영속화, 7일 만료. 해석 결과·메시지는 저장하지 않음.
- **F3023**: `calendar_store.py`(CalendarProvider 인터페이스 + LocalCalendar), 로컬 서버 API 툴 2개, `/api/calendar/*`, Agent 의 일정 충돌 확인(판정과 별도).
- **응답 품질**: LLM 보조 설명은 기본 끔(숫자는 검증되지만 의미 오류를 막지 못함).
- **미구현**: F3022(Vector DB 없음), F3023 의 Google 구현체(OAuth 자격 증명 없음).

## 18. Phase 8.1 구현 결과

- **F3019 실행 타임라인**: `agent/runs.py` 의 `Recorder` 가 단계·Tool·재계획·검증·차단을 실제 순서대로 `run.timeline` 에 기록하고, `AgentSteps.vue` 가 재계획·차단이 있었던 실행만 흐름으로 펼친다. 취소·시간 초과로 끝나면 열린 항목을 `interrupted` 로 닫는다.
- **병렬 작업 묶음**: `worker.run_tasks` 가 의존이 없는 두 묶음(작품 체인 / 도시→날씨)을 동시에 실행한다. 호출 횟수·예산 카운터는 잠금으로 보호한다. 정상 경로 중앙값 8.17초 → 6.23초.
- **검증 기반 재구성 규칙 변경**: 로깅 Agent 가 이상을 찾아도 Planner 가 재구성한 목록이 남은 작업과 같으면 재계획하지 않는다(불필요한 재계획·카운터 소모 방지).
- **제외 사유**: 러닝타임이 없어 제외한 회차를 응답에 번호로 밝힌다.
- **재시도 UX**: 서버 재시작으로 이어 보던 실행이 사라지면 "다시 시도" 한 번으로 같은 요청을 다시 보낸다. "대화 지우기"와 새 요청의 경합을 막았다.
- **증빙 도구**: `scripts/measure_latency.py`, `scripts/capture_evidence.py`, `scripts/fault_server.py`(장애 주입 서버, 화면 검증용). 모든 스크립트는 임시 DB 를 쓰고 import 만으로 개발 DB 를 바꾸지 않는다.
