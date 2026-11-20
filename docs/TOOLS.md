# Tool 정의서

> 이 문서는 `backend/scripts/gen_docs.py` 가 `app/tools.py` 의 레지스트리(`catalog()`)에서 생성한다. 직접 고치지 말고 코드를 고친 뒤 다시 생성한다.

## 공통 규약

- 모든 Tool 은 `run_tool(name, **args)` 하나로 호출하고, **예외를 밖으로 던지지 않는다.**
- 성공: `{"ok": true, "data": {...}}` / 실패: `{"ok": false, "error": {"code": "...", "message": "..."}}` (message 는 사용자에게 보여도 되는 문장만 담는다)
- 실패 코드: `BAD_ARGUMENT` 잘못된 입력 · `NO_RESULT` 결과 없음 · `NOT_FOUND` 대상 없음 · `NO_RUNTIME` 러닝타임 없음 · `NO_SUNRISE` 일출 없음 · `AMBIGUOUS` 모호함 · `UPSTREAM` 외부 서버·저장소 오류
- `run_tool` 은 호출마다 `tool.call` · `tool.result`(소요 시간·성공 여부·코드) 이벤트를 남긴다. 예외가 나면 `tool.error`(예외 유형만) 후 `UPSTREAM` 실패로 바꾼다.
- 외부 API 는 모두 키가 필요 없는 공개 API 다. 그래서 'API 키 없음' 실패는 Tool 이 아니라 LLM(GMS) 쪽에만 있다 (`NOT_CONFIGURED`, VERIFICATION.md 참고).

## 종류

- **외부 API 툴 (`external`)**: 외부 서비스를 호출한다. 필수 구현 대상.
- **로컬 서버 API 툴 (`local`)**: 이 서비스가 가진 저장소(일정·Raid)를 감싼다 (F3023, 심화).

| 이름 | 종류 | Agent 계획에서 사용 | 설명 |
|---|---|---|---|
| `search_candidates` | external | 예 | 작품 이름이 있으면 그 제목의 후보를 찾을 때, 이름이 없으면 그 날짜의 편성 후보를 찾을 때 부른다. |
| `get_show_details` | external | 예 | 후보를 골랐고 그 작품의 시즌 구성이나 상세 정보가 필요할 때 부른다. |
| `get_show_runtime` | external | 예 | 후보의 식별자를 받은 뒤, 회차 러닝타임으로 종료 시각을 계산할 때 부른다. 러닝타임이 없으면 값을 만들지 않는다. |
| `get_dawn` | external | 예 | 마감을 일출로 잡았을 때, 시작 시각 이후 그 도시의 첫 일출이 필요할 때 부른다. date·start 는 그 도시의 현지 시각이다. |
| `search_places` | external | 예 | 도시 이름으로 후보 지역(좌표 포함)을 찾을 때 부른다. 좌표를 이미 알면 부르지 않는다. |
| `get_next_sunrise` | external | 아니오 (API 전용) | 좌표가 있고, 지금 이후 첫 일출 시각이 필요할 때 부른다. |
| `get_night_weather` | external | 예 | 야외 시청이거나 밤 날씨를 같이 보여 줄 때 부른다. 작품 길이를 날씨로 바꾸지 않는다. |
| `get_free_busy` | local | 예 | 그 도시의 현지 날짜에 이미 잡힌 일정이 있는지 조회한다. 새 Raid 가 기존 일정과 겹치는지 볼 때 부른다. |
| `create_calendar_event` | local | 아니오 (API 전용) | 저장된 Raid 를 일정에 등록한다. 입력은 Raid 식별자 하나뿐이고 제목·시각은 저장소에서 읽는다. |

## `search_candidates` (external)

작품 이름이 있으면 그 제목의 후보를 찾을 때, 이름이 없으면 그 날짜의 편성 후보를 찾을 때 부른다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `query` | str | null |
| `date` | YYYY-MM-DD | null |
| `country` | KR | US |

**성공 출력 (`data`)**: {mode, query, requested_date, actual_date, estimated, country, shows:[{show_id, title, season, number, episode_name, premiered, genres, average_runtime, image}]}

**실패 케이스**: BAD_ARGUMENT(날짜 형식), NO_RESULT(검색 결과 없음), UPSTREAM(TVMaze 오류·429)

## `get_show_details` (external)

후보를 골랐고 그 작품의 시즌 구성이나 상세 정보가 필요할 때 부른다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `show_id` | int |

**성공 출력 (`data`)**: {show_id, title, genres, status, premiered, average_runtime, rating, image, url, seasons:[{season, episode_count, premiere_date}], source}  — average_runtime 은 표시용이며 계산에 쓰지 않는다

**실패 케이스**: BAD_ARGUMENT(id 가 숫자 아님), NO_RESULT(작품 없음), UPSTREAM

## `get_show_runtime` (external)

후보의 식별자를 받은 뒤, 회차 러닝타임으로 종료 시각을 계산할 때 부른다. 러닝타임이 없으면 값을 만들지 않는다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `show_id` | int |
| `season` | int |
| `number` | int | null |

**성공 출력 (`data`)**: {show_id, title, season, genres, url, episodes:[{season, number, name, runtime|null}], scope}  — 러닝타임이 비어 있으면 null 로 두고 값을 만들지 않는다

**실패 케이스**: BAD_ARGUMENT, NO_RESULT(시즌·회차 없음), NO_RUNTIME(모든 회차의 러닝타임이 비어 있음), UPSTREAM

## `get_dawn` (external)

마감을 일출로 잡았을 때, 시작 시각 이후 그 도시의 첫 일출이 필요할 때 부른다. date·start 는 그 도시의 현지 시각이다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `area` | str |
| `date` | YYYY-MM-DD (현지) |
| `start` | HH:MM (현지) |

**성공 출력 (`data`)**: {area, resolved_name, lat, lon, tz, start_at, start_ambiguous, sunrise_at, day_sunrise_at, day_sunset_at, source}  — sunrise_at 은 시작 이후 첫 일출, 모든 시각은 오프셋이 붙은 ISO

**실패 케이스**: BAD_ARGUMENT(시각 형식·DST 로 존재하지 않는 시각), NO_RESULT/AMBIGUOUS(도시 특정 불가), NO_SUNRISE(극야·백야), UPSTREAM

## `search_places` (external)

도시 이름으로 후보 지역(좌표 포함)을 찾을 때 부른다. 좌표를 이미 알면 부르지 않는다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `query` | str |

**성공 출력 (`data`)**: {query, places:[{name, region, country, kind, lat, lon}], source}  — 도시(city/town)를 앞에 둔다

**실패 케이스**: BAD_ARGUMENT(빈 이름), NO_RESULT, UPSTREAM

## `get_next_sunrise` (external)

좌표가 있고, 지금 이후 첫 일출 시각이 필요할 때 부른다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `lat` | float |
| `lon` | float |

**성공 출력 (`data`)**: {lat, lon, tz, now, sunrise_at, source}

**실패 케이스**: BAD_ARGUMENT(시간대 없는 시각), NO_SUNRISE, UPSTREAM

## `get_night_weather` (external)

야외 시청이거나 밤 날씨를 같이 보여 줄 때 부른다. 작품 길이를 날씨로 바꾸지 않는다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `area` | str |
| `date` | YYYY-MM-DD |
| `hour` | int |

**성공 출력 (`data`)**: {area, resolved_name, date, hour, timezone, temperature_c, precipitation_mm, precip_probability, cloud_cover_pct, weather_code, condition, source}  — 표시용이며 러닝타임·일출 계산에 쓰지 않는다

**실패 케이스**: BAD_ARGUMENT(날짜·시각), NO_RESULT(예보 범위 밖·해당 시각 값 없음), UPSTREAM

## `get_free_busy` (local)

그 도시의 현지 날짜에 이미 잡힌 일정이 있는지 조회한다. 새 Raid 가 기존 일정과 겹치는지 볼 때 부른다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `date` | YYYY-MM-DD (현지) |
| `tz` | IANA 시간대 (기본 UTC) |

**성공 출력 (`data`)**: {date, tz, busy:[{start, end, summary}]}  — 그 도시 현지 날짜와 겹치는 일정. 일정이 없으면 busy 는 빈 목록이고, 못 읽었으면 실패다

**실패 케이스**: BAD_ARGUMENT(날짜·시간대), UPSTREAM(저장소 오류)

## `create_calendar_event` (local)

저장된 Raid 를 일정에 등록한다. 입력은 Raid 식별자 하나뿐이고 제목·시각은 저장소에서 읽는다.

**입력**

| 파라미터 | 형식 |
|---|---|
| `raid_id` | int |

**성공 출력 (`data`)**: {event_id, created, raid_id, summary, start, end}  — 입력은 raid_id 하나, 제목·시각은 Raid 에서 읽는다. 같은 Raid 는 한 번만 등록한다(created=false)

**실패 케이스**: BAD_ARGUMENT(id 형식·시각 없음), NOT_FOUND(Raid 없음), UPSTREAM

## 등록과 확장 방법

1. `app/tools.py` 에 함수를 만든다. 함수는 `ok(data)` 또는 `fail(code, message)` 만 돌려준다.
2. `TOOLS_FN` 에 이름으로 등록하고, `TOOLS` 에 이름·종류·설명·입력 형식을 적는다 (Agent 에는 이 명세만 넘어간다).
3. Agent 가 쓸 Tool 이면 `app/agent/schemas.py` 의 `ALLOWED_TOOLS` 와 `validate_tool_args` 에 추가하고, `planner.make_tasks` 가 작업으로 만들게 한다. 계획에 없는 Tool 은 Worker 의 호출 관문이 막는다.
4. `tests/test_checklist_items.py::test_every_tool_returns_failure_shape_on_bad_input_without_raising` 의 입력 표에 한 줄을 추가한다 (등록된 Tool 과 표의 이름이 다르면 테스트가 실패한다).

### 일정 구현체 교체 (F3023)

일정 Tool 은 `CalendarProvider` 두 메서드(`busy(day, tz)`, `insert(summary, start, end, raid_id)`)만 안다. `app/main.py` 의 `set_calendar(LocalCalendar(...), store)` 를 다른 구현체로 바꾸면 Tool 의 입출력은 그대로다 (`tests/test_calendar.py::test_swapping_the_provider_keeps_the_tool_input_and_output_shape`). **Google Calendar 구현체는 OAuth 자격 증명이 없어 만들지 않았다.**
