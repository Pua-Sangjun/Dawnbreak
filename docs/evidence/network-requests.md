# 화면이 호출한 백엔드 API (브라우저 요청 기록)

실제 브라우저(Chromium)에서 각 화면을 열었을 때 발생한 `/api/*` 요청이다(2026-11-20). 모든 화면의 데이터는 백엔드 API 로 표시되고, 첫 요청은 서버가 소유자 토큰·세션을 발급하는 `POST /api/session` 이다.

| 화면 | 요청 |
|---|---|
| `/console` (Commander Console) | `POST /api/session` → `GET /api/chat/history` (전송 시 `POST /api/chat` → `GET /api/chat/runs/{id}` 폴링 → `GET /api/chat/history`) |
| `/raids` (계획 관리) | `POST /api/session` → `GET /api/raids` |
| `/logs` (Mission Log) | `POST /api/session` → `GET /api/logs` (세션을 열면 `GET /api/logs/{session_id}`) |
| `/monitor` (System Monitor) | `POST /api/session` → `GET /api/monitor/summary?hours=24` |

`/intel` 은 로드 시점에 요청이 없고 검색할 때 `GET /api/intel/shows` 를 부른다(이 기록에는 검색 전 로드만 있다). 대화 전송 흐름(`POST /api/chat`, 폴링)은 서버 로그(`docs/log-samples`)와 `frontend/tests` 로 확인했다.
