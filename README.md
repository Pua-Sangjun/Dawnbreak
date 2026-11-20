# DAWN BREAK

> One Night. One Raid. Before Dawn.

TV 에피소드를 고르면 **일출 전에 다 볼 수 있는지** 계산해 주는 웹 앱이다. Commander(사용자)는 Raid(정주행 계획)를 직접 설정하거나, **Commander Console** 에서 말로 요청하면 LangGraph Agent 가 TVMaze·Sunrise-Sunset·Open-Meteo·Photon 을 조회해 판정한다. 판정은 LLM 이 아니라 서버의 `judge.py` 가 계산한다 (Sunrise Breach = 일출 초과, Raid Cleared = 일출 전 완료).

- 백엔드: Python · FastAPI · LangGraph · SQLite — `backend/`
- 프론트엔드: Vue 3 · JavaScript · CSS(Vite) — `frontend/`
- LLM: SSAFY GMS (OpenAI 호환). 서버에서만 호출하고 키는 브라우저로 나가지 않는다.

## 실행 방법

검증 환경은 Python 3.14.7, Node 24.20.0, npm 11.19.0, macOS다. 최신 점검에서 백엔드 테스트 385개(라이브 19개 건너뜀), 프론트엔드 테스트 215개, Vite 빌드가 통과했다. `.env.example`을 복사해 로컬 `.env`를 만들고 필요한 키를 설정한다.

### 1. 백엔드

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # 아래 "API 키" 참고
uvicorn app.main:app --port 8000
```

### 2. 프론트엔드

```bash
cd frontend
npm install
npm run dev                  # http://localhost:5173  (/api 는 8000 으로 프록시)
```

### 3. 테스트

```bash
cd backend  && .venv/bin/python -m pytest -q                 # 실제 GMS 를 부르지 않는다 (FakeLLM, 녹화된 외부 API 응답)
cd frontend && npm test                                       # Vitest (mock)
cd backend  && DAWNBREAK_LIVE=1 .venv/bin/python -m pytest tests/live -q   # 실제 GMS 호출 (키 필요, 별도 실행)
```

## API 키 발급과 설정

외부 데이터 API(TVMaze · Sunrise-Sunset · Open-Meteo · Photon)는 **키가 필요 없다.** 키가 필요한 것은 LLM(GMS) 하나다.

1. SSAFY GMS(https://gms.ssafy.io/web/)에서 키를 발급받는다 (OpenAI 계정 키가 아니다).
2. `backend/.env.example` 을 `backend/.env` 로 복사하고 `GMS_API_KEY` 에 붙여넣는다. `GMS_BASE_URL`, `GMS_MODEL` 도 같은 파일에 있다.
3. `.env` 는 `.gitignore` 대상이다. 키는 코드·로그·프론트로 나가지 않는다.

키가 없으면 Commander Console 만 "설정되지 않았다"는 안내를 하고, Raid 설정·판정·저장·일정 기능은 그대로 동작한다.

선택 환경 변수: `DAWNBREAK_DB`(DB 파일, 기본 `data/dawnbreak.db`), `DAWNBREAK_TODAY`(데모용 오늘 고정), `DAWNBREAK_CONTEXT_TTL_HOURS`(대화 조건 보관 시간, 기본 168), `DAWNBREAK_WORKER_LLM=0` / `DAWNBREAK_VERIFIER=0`(F3021 전후 비교용 스위치), `DAWNBREAK_EXPLAIN=1`(판정 뒤 LLM 보조 설명 켜기, 기본 꺼짐).

## 기능

### 필수 기능

| 영역 | 내용 |
|---|---|
| Tool | 외부 API 툴 7개(작품 검색·상세·러닝타임, 일출, 도시 검색, 다음 일출, 밤 날씨). 예외 없이 `ok`/`error` 형식으로 반환 → [docs/TOOLS.md](docs/TOOLS.md) |
| Agent | 요청 분석 → 계획 → Tool 실행 → 판정 → 응답 (LangGraph). 재계획 최대 3회, 확보한 결과 재사용, 대화 맥락 유지 → [docs/AGENT_DESIGN.md](docs/AGENT_DESIGN.md) |
| 로깅 | EventBus → 로깅 Agent(SQLite). 세션별 로그 목록·상세·삭제 API, 로그 수정 API 없음 |
| 계획 관리 | Raid 저장·수정·삭제, 시간이 겹치는 Raid 알림 |
| 화면 | Command Center · Commander Console(대화, 실행 단계·Tool 이력 실시간 표시, 재계획이 일어난 지점을 실제 이벤트 순서로 표시)  · Intel Database · Raid Setup · Raid Analysis · Raids · Mission Log · System Monitor |

### 심화 기능 적용 요약

| ID | 상태 | 요약 |
|---|---|---|
| F3020 로깅 Agent 이상 징후 | 적용 | 반복 호출·과도한 재계획·계획 외 Tool 호출을 규칙으로 판정, 근거가 없으면 「판정 불가」, 이상 실행에만 LLM 원인 진단(판정과 분리 저장) |
| F3021 Planner·Worker 분리 | 적용 | Planner(작업 목록) / Worker(Tool 실행, 결과 없음 등에만 LLM 으로 인자 수정) / 로깅 Agent(검증·진단). 켬/끔 비교는 [docs/VERIFICATION.md](docs/VERIFICATION.md) |
| F3022 RAG 검색 Tool | **미적용** | 2회차 Vector DB 가 없어 선택하지 않음 |
| F3023 캘린더 연동 | 적용 | 로컬·Google Calendar 구현체와 조회·등록 Tool을 제공한다. 일정 충돌 시 종합 적합성을 부적합으로 표시한다. |

요구사항별 충족 현황: [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) · API 명세: [docs/API.md](docs/API.md) · 검증 결과: [docs/VERIFICATION.md](docs/VERIFICATION.md) · 증빙 색인(스크린샷·실행 로그·테스트): [docs/EVIDENCE.md](docs/EVIDENCE.md) · **최종 제출 감사(미충족 항목 포함): [docs/SUBMISSION_AUDIT.md](docs/SUBMISSION_AUDIT.md)**

## 사용한 외부 API 의 출처와 이용 조건

**원문 대조일: 2026-11-20.** 아래 페이지의 원문 HTML 을 직접 내려받아 문구를 확인했고, 따옴표 안은 원문 그대로다. 법률 검토가 아니므로 **제출 전에 각 페이지를 한 번 더 읽는 것을 권한다.** 우리 구현과 맞지 않는 부분은 **미충족**으로 표시했다.

| API | 호출 한도 (원문) | 이용·상업 조건 (원문) | 출처 표시 의무 (원문) | 현재 구현 |
|---|---|---|---|---|
| TVMaze `api.tvmaze.com` (https://www.tvmaze.com/api) | "rate limited to allow at least 20 calls every 10 seconds per IP address", 초과 시 HTTP 429 → "back off for a few seconds". "Leaving more than 1 connection to our servers idle may result in your IP getting blocked." 고유한 User-Agent 를 "strongly recommend" | "Use of the TVmaze API is licensed by CC BY-SA. … the data can freely be used **for any purpose**, as long as TVmaze is properly credited as source and your usage complies with the ShareAlike provision." | "linking back to TVmaze from within your application" | 충족: 화면 하단에 링크, 고유 User-Agent 사용, 10분 캐시 |
| Sunrise-Sunset `api.sunrise-sunset.org` (https://sunrise-sunset.org/api) | "The API is free of charge for reasonable request volumes." 초과 시 429 + `Retry-After` | 상업 이용: **원문에 명시 없음** | "Attribution is required. Credit Sunrise-Sunset.org wherever people can see where the data comes from: … a visible link to sunrise-sunset.org next to the data, or in the app's About or Credits screen." | 충족(해석 필요): 화면 하단 공용 푸터에 링크. 데이터 바로 옆 링크는 없다 |
| Open-Meteo `api.open-meteo.com` (https://open-meteo.com/en/terms, /en/licence) | "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute." | "You may only use the free API services for non-commercial purposes." 비상업 예: "Private or non-profit websites or apps that do not have subscriptions or advertising", "Use in educational content". 상업 예: "Websites or apps that have subscriptions or display advertisements" | "You must include a link **next to any location Open-Meteo data are displayed**, for example: Weather data by Open-Meteo.com" + CC BY 4.0 라이선스 링크 | **충족 (Phase 8.2)**: 날씨를 보여 주는 곳 옆에 링크 — `frontend/src/components/ui/SourceCredit.vue`(source=weather)를 `WeatherPanel.vue`와 Console 판정 카드(`ChatMessage.vue`, 날씨가 있을 때)에 붙였고 푸터에도 유지 |
| Photon `photon.komoot.io` (https://github.com/komoot/photon, README) | "as long as the number of requests stay in a reasonable limit. Extensive usage will be throttled or completely banned." 수치 한도 없음 | "We do not give guarantees for availability". 소프트웨어 라이선스 Apache-2.0 | README 는 데이터가 OpenStreetMap 임을 밝힌다. OSM 원문(https://www.openstreetmap.org/copyright): "Where you use OpenStreetMap data, you are required to … Provide credit to OpenStreetMap by displaying our attribution notice" + ODbL 명시 | **충족 (Phase 8.2)**: "© OpenStreetMap contributors" + ODbL 링크 — `SourceCredit.vue`(source=place)를 도시 선택 `PlacePicker.vue`와 Console 판정 카드에, 푸터(`AppShell.vue`)에 표기. Photon 데모 서버 자체의 표기 요구는 원문에 없고 OSM 데이터 표기 의무를 따랐다 |

이 프로젝트는 교육용 과제이며 광고·구독이 없어 Open-Meteo 의 비상업 조건에 해당한다고 판단했지만 **최종 해석은 제출자 몫이다.** 상업 서비스로 바꾸면 Open-Meteo 유료 플랜이나 다른 데이터 원천이 필요하다. 표기 위치와 브라우저 확인 결과는 `docs/SUBMISSION_AUDIT.md` 의 Phase 8.2 절에 있다.

서버는 같은 요청을 10분간 캐시하고 도시 좌표를 재사용해 호출 수를 줄인다. 외부 API 가 느리거나 실패해도 그 API 를 쓰는 기능만 영향을 받는다.

## 폴더

```
backend/app/        FastAPI 앱 — judge.py(판정) · tools.py(Tool) · agent/(Planner·Worker·로깅 Agent·그래프) · api/ · events.py · logging_agent.py
backend/tests/      pytest — live/ 는 실제 GMS (기본 실행에서 제외)
backend/scripts/    verify_scenarios.py(대표 시나리오·전후 비교) · gen_docs.py(Tool·API 문서 생성) · fault_server.py(화면 검증용 장애 주입)
frontend/src/       Vue 앱 — views/ · components/ · composables/ · services/
docs/               설계·Tool·API·요구사항·검증 문서
```

## 알려진 제한

- 대화 기록은 서버 메모리에만 있다(재시작하면 비워짐). 조건만 SQLite 에 7일간 보관한다.
- 대표 요청 1건의 처리 시간은 약 6초다(LLM 약 2초 + 외부 API 호출. 서로 의존하지 않는 두 묶음은 병렬). 외부 API 속도에 따라 달라진다.
- 일정 등록은 API에서 제공한다. Google Calendar를 사용하려면 `CALENDAR_PROVIDER=google` 및 `GOOGLE_*` 설정을 입력한 뒤 백엔드에서 `python -m scripts.google_connect`로 연결한다. RAG 검색은 미적용 상태다.
- 상세 목록은 [docs/VERIFICATION.md](docs/VERIFICATION.md) 의 "알려진 제한과 미확인 항목".
