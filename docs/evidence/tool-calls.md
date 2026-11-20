# Tool 호출 증빙 (실제 실행 결과)

실행 일시: 2026-11-20 14:49 (로컬) · 실제 외부 API · 임시 DB. 기준 날짜(오늘) = 2026-11-20.

## Agent 에 넘기는 Tool 목록 (이름 · 종류 · 설명 · 입력 스키마)

| 이름 | 종류 | 설명 | 입력 |
|---|---|---|---|
| `search_candidates` | external | 작품 이름이 있으면 그 제목의 후보를 찾을 때, 이름이 없으면 그 날짜의 편성 후보를 찾을 때 부른다. | `{"query": "str | null", "date": "YYYY-MM-DD | null", "country": "KR | US"}` |
| `get_show_details` | external | 후보를 골랐고 그 작품의 시즌 구성이나 상세 정보가 필요할 때 부른다. | `{"show_id": "int"}` |
| `get_show_runtime` | external | 후보의 식별자를 받은 뒤, 회차 러닝타임으로 종료 시각을 계산할 때 부른다. 러닝타임이 없으면 값을 만들지 않는다. | `{"show_id": "int", "season": "int", "number": "int | null"}` |
| `get_dawn` | external | 마감을 일출로 잡았을 때, 시작 시각 이후 그 도시의 첫 일출이 필요할 때 부른다. date·start 는 그 도시의 현지 시각이다. | `{"area": "str", "date": "YYYY-MM-DD (현지)", "start": "HH:MM (현지)"}` |
| `search_places` | external | 도시 이름으로 후보 지역(좌표 포함)을 찾을 때 부른다. 좌표를 이미 알면 부르지 않는다. | `{"query": "str"}` |
| `get_next_sunrise` | external | 좌표가 있고, 지금 이후 첫 일출 시각이 필요할 때 부른다. | `{"lat": "float", "lon": "float"}` |
| `get_night_weather` | external | 야외 시청이거나 밤 날씨를 같이 보여 줄 때 부른다. 작품 길이를 날씨로 바꾸지 않는다. | `{"area": "str", "date": "YYYY-MM-DD", "hour": "int"}` |
| `get_free_busy` | local | 그 도시의 현지 날짜에 이미 잡힌 일정이 있는지 조회한다. 새 Raid 가 기존 일정과 겹치는지 볼 때 부른다. | `{"date": "YYYY-MM-DD (현지)", "tz": "IANA 시간대 (기본 UTC)"}` |
| `create_calendar_event` | local | 저장된 Raid 를 일정에 등록한다. 입력은 Raid 식별자 하나뿐이고 제목·시각은 저장소에서 읽는다. | `{"raid_id": "int"}` |

외부 API 툴은 키가 필요 없는 공개 API 라 '키 비움' 실패는 없다. 모든 실패는 아래처럼 예외 없이 `{ok:false, error:{code,message}}` 로 돌아온다.
※ `create_calendar_event` 의 '정상 호출' 예는 저장된 Raid 가 없는 임시 DB 라서 `NOT_FOUND`(정상적인 실패 응답 형식)로 돌아온다. 성공 호출(등록·중복 등록)은 `backend/tests/test_calendar.py` 에서 확인한다.

## `search_candidates`

- 정상 호출 `{"query": "Stranger Things"}`

  ```
  {"ok": true, "data": {"mode": "title", "query": "Stranger Things", "requested_date": null, "actual_date": null, "estimated": false, "country": null, "shows": [{"show_id": 2993, "title": "Stranger Things", "season": null, "number": null, "episode_name": null, "premiered": "2016-07-15", "genres": ["Drama", "Horror", "Science-Fiction"], "average_runtime": 65, "image": "https://static.tvmaze.com/uploads/images/medium_portrait/595/1489169.jpg"}, {"show_id": 32942, "title": "Beyond Stranger Things", "season": null, "numb …(이하 962자 생략)
  ```

- 실패 호출(잘못된 입력) `{"date": "soon"}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "날짜는 YYYY-MM-DD 형식이어야 합니다."}}
  ```

## `get_show_details`

- 정상 호출 `{"show_id": 2993}`

  ```
  {"ok": true, "data": {"show_id": 2993, "title": "Stranger Things", "genres": ["Drama", "Horror", "Science-Fiction"], "status": "Ended", "premiered": "2016-07-15", "average_runtime": 65, "rating": 8.4, "image": "https://static.tvmaze.com/uploads/images/medium_portrait/595/1489169.jpg", "url": "https://www.tvmaze.com/shows/2993/stranger-things", "seasons": [{"season": 1, "episode_count": 8, "premiere_date": "2016-07-15"}, {"season": 2, "episode_count": 9, "premiere_date": "2017-10-27"}, {"season": 3, "episode_count": …(이하 193자 생략)
  ```

- 실패 호출(잘못된 입력) `{"show_id": "x"}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "작품 id는 숫자여야 합니다."}}
  ```

## `get_show_runtime`

- 정상 호출 `{"show_id": 2993, "season": 1}`

  ```
  {"ok": true, "data": {"show_id": 2993, "title": "Stranger Things", "season": 1, "genres": ["Drama", "Horror", "Science-Fiction"], "url": "https://www.tvmaze.com/shows/2993/stranger-things", "episodes": [{"season": 1, "number": 1, "name": "Chapter One: The Vanishing of Will Byers", "runtime": 49}, {"season": 1, "number": 2, "name": "Chapter Two: The Weirdo on Maple Street", "runtime": 56}, {"season": 1, "number": 3, "name": "Chapter Three: Holly, Jolly", "runtime": 52}, {"season": 1, "number": 4, "name": "Chapter Fo …(이하 389자 생략)
  ```

- 실패 호출(잘못된 입력) `{"show_id": 2993, "season": "x"}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "작품 id와 시즌은 숫자여야 합니다."}}
  ```

## `get_dawn`

- 정상 호출 `{"area": "Seoul", "date": "2026-11-20", "start": "23:00"}`

  ```
  {"ok": true, "data": {"area": "Seoul", "resolved_name": "Seoul", "lat": 37.5666791, "lon": 126.9782914, "tz": "Asia/Seoul", "start_at": "2026-11-20T23:00:00+09:00", "start_ambiguous": false, "sunrise_at": "2026-11-21T07:17:38+09:00", "day_sunrise_at": "2026-11-20T07:16:35+09:00", "day_sunset_at": "2026-11-20T17:18:16+09:00", "source": "sunrise-sunset.org (v2)"}}
  ```

- 실패 호출(잘못된 입력) `{"area": "Seoul", "date": "2026-13-40", "start": "25:00"}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "날짜는 YYYY-MM-DD 형식이어야 합니다."}}
  ```

## `search_places`

- 정상 호출 `{"query": "Seoul"}`

  ```
  {"ok": true, "data": {"query": "Seoul", "places": [{"name": "Seoul", "region": "", "country": "South Korea", "kind": "city", "lat": 37.5666791, "lon": 126.9782914}, {"name": "Seoul National University Gwanak Campus", "region": "", "country": "South Korea", "kind": "house", "lat": 37.458115, "lon": 126.9521607}, {"name": "Seoul National University Pyeongchang Campus", "region": "Gangwon State", "country": "South Korea", "kind": "house", "lat": 37.5484041, "lon": 128.4385961}, {"name": "Seoul Station", "region": "",  …(이하 237자 생략)
  ```

- 실패 호출(잘못된 입력) `{"query": ""}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "도시 이름이 비어 있습니다."}}
  ```

## `get_next_sunrise`

- 정상 호출 `{"lat": 37.5667, "lon": 126.9783}`

  ```
  {"ok": true, "data": {"lat": 37.5667, "lon": 126.9783, "tz": "Asia/Seoul", "now": "2026-11-20T14:49:40.898161+09:00", "sunrise_at": "2026-11-21T07:17:38+09:00", "source": "sunrise-sunset.org (v2)"}}
  ```

- 실패 호출(잘못된 입력) `{"lat": "x", "lon": 0}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "좌표는 숫자여야 합니다."}}
  ```

## `get_night_weather`

- 정상 호출 `{"area": "Seoul", "date": "2026-11-20", "hour": 23}`

  ```
  {"ok": true, "data": {"area": "Seoul", "resolved_name": "Seoul", "date": "2026-11-20", "hour": 23, "timezone": "Asia/Seoul", "temperature_c": -2.2, "precipitation_mm": 0.0, "precip_probability": 0, "cloud_cover_pct": 11, "weather_code": 0, "condition": "맑음", "source": "open-meteo.com"}}
  ```

- 실패 호출(잘못된 입력) `{"area": "Seoul", "date": "bad", "hour": 99}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "날짜는 YYYY-MM-DD 형식이어야 합니다."}}
  ```

## `get_free_busy`

- 정상 호출 `{"date": "2026-11-20", "tz": "Asia/Seoul"}`

  ```
  {"ok": true, "data": {"date": "2026-11-20", "tz": "Asia/Seoul", "busy": []}}
  ```

- 실패 호출(잘못된 입력) `{"date": "bad"}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "날짜는 YYYY-MM-DD 형식이어야 합니다."}}
  ```

## `create_calendar_event`

- 정상 호출 `{"raid_id": 999}`

  ```
  {"ok": false, "error": {"code": "NOT_FOUND", "message": "999번 Raid 가 없습니다."}}
  ```

- 실패 호출(잘못된 입력) `{"raid_id": "x"}`

  ```
  {"ok": false, "error": {"code": "BAD_ARGUMENT", "message": "Raid id 는 정수여야 합니다."}}
  ```
