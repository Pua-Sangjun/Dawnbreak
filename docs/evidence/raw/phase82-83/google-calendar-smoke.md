# Google Calendar 실제 연동 확인 (F3023, 2026-11-20)

`python -m scripts.google_connect --smoke` — 실제 Google Calendar API, 테스트 사용자 계정 1개, 테스트 일정은 마지막에 삭제.
토큰·클라이언트 비밀은 출력하지 않았다.

| 확인 | 결과 |
|---|---|
| OAuth 동의 (웹 애플리케이션 클라이언트, 범위 calendar.events, 테스트 모드) | 연결됨, refresh 토큰을 서버 DB(google_oauth 표)에 저장 |
| 조회(busy) 전 | 일정 0건 |
| 등록(insert) | `{"event_id": "google-dbraid987654", "created": true}` |
| 같은 Raid 재등록 | `{"event_id": "google-dbraid987654", "created": false}` (중복 방지) |
| 조회 후 | 일정 1건, 필드 `end, start, summary` (로컬 구현체와 같은 모양) |
| 테스트 일정 삭제 | HTTP 204 |
| 앱 Tool 경로 (`CALENDAR_PROVIDER=google`, 저장된 토큰, 재로그인 없음) | `get_free_busy` ok, 응답 필드 `busy, date, tz` (로컬과 같음) |

시도 기록: 첫 시도 `redirect_uri_mismatch`(Cloud 에 등록한 리디렉션 URI 가 `.env` 와 달랐음) → 등록 수정, 둘째 시도 `access_denied`(테스트 사용자 미등록) → 등록 수정 후 셋째 시도 성공.
