# API 명세서

> 이 문서는 `backend/scripts/gen_docs.py` 가 FastAPI 의 OpenAPI(`/openapi.json`, `/docs`)에서 생성한다. 실행 중인 서버의 `/docs` 와 같은 내용이다.

## 공통

- 모든 `/api/*`(세션 발급과 `/api/health` 제외)는 서버가 발급한 **소유자 토큰**이 있어야 한다: 헤더 `X-Owner-Token`, `X-Session-Id`. 없거나 위조되면 `401`.
- 오류 본문: `{"detail": {"code": "...", "message": "..."}}` — message 는 사용자에게 보여도 되는 문장이고 내부 예외·스택·키는 담지 않는다.
- 입력 검증 실패는 `422`. 존재하지 않거나 **다른 소유자의** 대화·실행은 `404`.

| 메서드 | 경로 | 설명 | 요청 본문 | 응답 |
|---|---|---|---|---|
| GET | `/api/calendar/busy` | 그 도시 현지 날짜의 일정 조회 (get_free_busy) | - | {date, tz, busy} |
| POST | `/api/calendar/events` | Raid 를 일정에 등록 (create_calendar_event). 식별자만 받고 제목·시각은 서버가 Raid 에서 읽는다 | `EventIn` | 201 {event_id, created, ...} |
| POST | `/api/chat` | Commander Console 요청 시작 (실행은 백그라운드). 같은 세션에 진행 중인 실행이 있으면 409, 서버가 바쁘면 503 | `ChatIn` | 202 {run_id, status} |
| GET | `/api/chat/graph` | LangGraph 구조 (mermaid) | - | {steps, mermaid} |
| GET | `/api/chat/history` | 현재 세션의 대화 기록, 진행 중 실행, 서버가 기억하는 확정 조건(context) | - | {messages, active_run, context} |
| DELETE | `/api/chat/history` | 대화 기록과 저장된 조건 삭제 (진행 중이면 409) | - | {cleared} |
| GET | `/api/chat/runs/{run_id}` | 실행 상태 조회: steps · plan · tool_calls · replans · inspection · diagnosis · result · error | - | 실행 스냅샷 |
| DELETE | `/api/chat/runs/{run_id}` | 실행 취소 | - | {cancelled} |
| GET | `/api/dawn` | 시작 시각 이후 첫 일출 (get_dawn) | - | 일출 정보 |
| GET | `/api/health` | 상태 확인 | - | {status} |
| GET | `/api/intel/shows` | 작품 검색 (search_candidates) | - | {shows} |
| GET | `/api/intel/shows/{show_id}` | 작품 상세와 시즌 목록 (get_show_details) | - | 작품 정보 |
| GET | `/api/intel/shows/{show_id}/episodes` | 시즌의 에피소드와 러닝타임 (get_show_runtime) | - | {episodes} |
| GET | `/api/logs` | 내 실행 로그 세션 목록 | - | [{session_id, events, started_at, warnings, errors}] |
| GET | `/api/logs/{session_id}` | 세션 상세 — 이벤트를 발생 순서대로 | - | {session_id, events} |
| DELETE | `/api/logs/{session_id}` | 세션 로그 삭제 (로그 수정 API 는 없다) | - | 204 |
| GET | `/api/monitor/summary` | System Monitor 집계: API 상태 · 이상 징후 · 판정 불가 규칙 · Agent 요약 · 진단 | - | 집계 |
| GET | `/api/places` | 도시 검색 (search_places) | - | {query, places} |
| POST | `/api/raid/judge` | Raid 판정 (judge.py). 서버가 일출을 조회해 계산한다 | `JudgeRequest` | `JudgeResponse` |
| GET | `/api/raids` | 저장된 Raid 목록 (겹치는 Raid id 포함) | - | [`RaidOut`] |
| POST | `/api/raids` | Raid 저장. 서버가 판정을 다시 계산해 스냅샷으로 저장하고 겹치는 Raid 를 함께 알린다 | `RaidIn` | `RaidOut` |
| GET | `/api/raids/{raid_id}` | Raid 상세 | - | `RaidOut` |
| PUT | `/api/raids/{raid_id}` | Raid 수정 (판정을 다시 계산) | `RaidIn` | `RaidOut` |
| DELETE | `/api/raids/{raid_id}` | Raid 삭제 | - | 204 |
| POST | `/api/session` | 소유자 토큰과 세션 발급 (인증 없이 호출) | - | {session_id, owner_token, reused} |
| GET | `/api/sunrise/next` | 좌표의 다음 일출 (get_next_sunrise) | - | {sunrise_at, tz} |
| GET | `/api/weather` | 그날 밤 날씨 (get_night_weather, 표시용) | - | 날씨 정보 |

## 스키마

### `ChatIn`

| 필드 | 형식 | 필수 |
|---|---|---|
| `message` | string | 예 |

### `EpisodeIn`

| 필드 | 형식 | 필수 |
|---|---|---|
| `season` | integer | null | 아니오 |
| `number` | integer | null | 아니오 |
| `name` | string | null | 아니오 |
| `runtime` | integer | null | 아니오 |

### `EventIn`

| 필드 | 형식 | 필수 |
|---|---|---|
| `raid_id` | integer | 예 |

### `JudgeRequest`

| 필드 | 형식 | 필수 |
|---|---|---|
| `episodes` | [`EpisodeIn`] | 아니오 |
| `area` | string | 예 |
| `lat` | number | null | 아니오 |
| `lon` | number | null | 아니오 |
| `date` | string | 예 |
| `start` | string | null | 아니오 |

### `JudgeResponse`

| 필드 | 형식 | 필수 |
|---|---|---|
| `verdict` | string | null | 예 |
| `place` | `Place` | 예 |
| `start_provided` | boolean | 예 |
| `total_runtime_min` | integer | 예 |
| `episode_count` | integer | 예 |
| `excluded` | [object] | 예 |
| `timeline` | [object] | 예 |
| `caution_min` | integer | 예 |
| `start_at` | string | null | 예 |
| `finish_at` | string | null | 예 |
| `sunrise_at` | string | 예 |
| `latest_start_at` | string | 예 |
| `safe_start_at` | string | 예 |
| `time_to_sunrise_min` | integer | null | 예 |
| `buffer_min` | integer | null | 예 |
| `warnings` | [string] | 예 |
| `sources` | [string] | 예 |

### `Place`

| 필드 | 형식 | 필수 |
|---|---|---|
| `resolved_name` | string | null | 예 |
| `tz` | string | 예 |
| `lat` | number | 예 |
| `lon` | number | 예 |

### `RaidIn`

| 필드 | 형식 | 필수 |
|---|---|---|
| `episodes` | [`EpisodeIn`] | 아니오 |
| `area` | string | 예 |
| `lat` | number | null | 아니오 |
| `lon` | number | null | 아니오 |
| `date` | string | 예 |
| `start` | string | 예 |
| `title` | string | 예 |
| `show_id` | integer | null | 아니오 |

### `RaidOut`

| 필드 | 형식 | 필수 |
|---|---|---|
| `id` | integer | 예 |
| `title` | string | 예 |
| `show_id` | integer | null | 예 |
| `area` | string | 예 |
| `lat` | number | null | 예 |
| `lon` | number | null | 예 |
| `tz` | string | 예 |
| `date` | string | 예 |
| `start` | string | 예 |
| `episodes` | [object] | 예 |
| `analysis` | `JudgeResponse` | 예 |
| `created_at` | string | 예 |
| `updated_at` | string | 예 |
| `overlaps` | [object] | 아니오 |
| `overlap_ids` | [integer] | 아니오 |

## Agent 실행과 로그 관리

- **계획·실행**: `POST /api/chat`(202, `run_id`) → `GET /api/chat/runs/{id}` 를 폴링하면 `steps`(실제 단계 상태) · `plan` · `tool_calls` · `replans` · `inspection`(로깅 Agent 검증) · `diagnosis`(LLM 진단, 판정과 분리) · `result` · `error` 를 읽는다. `DELETE /api/chat/runs/{id}` 는 취소.
- **대화**: `GET/DELETE /api/chat/history` (대화 기록과 서버가 기억하는 확정 조건 `context`), `GET /api/chat/graph`(LangGraph 구조).
- **실행 로그**: `/api/logs`(세션 목록·상세·삭제 — 수정 API 는 없다), `/api/monitor/summary`(집계·이상 징후·Agent 요약).
