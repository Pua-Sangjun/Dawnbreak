# PROJECT_ANALYSIS — DAWN BREAK Phase 1

작성일: 2026-11-20 · 범위: 현황 분석, 요구사항 정리, 충돌 목록. 코드 변경 없음.

## 1. 현재 프로젝트 구조

```
AI_관통프로젝트/
├─ CLAUDE.md                          프로젝트 규칙 (디자인/용어/비즈니스 로직)
├─ AI코어프로젝트_3회차_요구사항정의서.pdf   요구사항 원본 (최우선, 28쪽)
├─ 1일차_FastAPI/ 2일차_Tool_에이전트/ 3일차_로깅_심화/   수업 연습용 틀 (재사용 가능)
└─ dawnbreak/
   ├─ public/assets/                  이미지 11개 (CLAUDE.md 경로와 모두 일치)
   └─ backend/app/                    __init__, clock, http_client, tools (321줄)
```

| 항목 | 결과 |
|---|---|
| package.json / Vue / 라우터 / 상태관리 / CSS | **모두 없음** (프론트엔드 미착수) |
| FastAPI main, Agent, EventBus, LoggingAgent, SQLite 저장소, Pydantic 스키마 | 없음 (수업 폴더에 틀만 있음) |
| 기존 Tool | `search_candidates`(F3002), `get_show_runtime`(F3003), `get_dawn`(F3004), `get_night_weather`(추가) |
| 환경 | Node 24.20 / npm 11.19 / Python 3.14.7 |
| 형상 관리 | git 저장소 아님, 루트 `.gitignore`·`.env.example` 없음 |

### 기존 tools.py 이슈 (코드 읽기 기반, 실행 검증 안 함)
1. `get_dawn`이 `"HH:MM"` 문자열만 반환 → 날짜·시간대 소실 (CLAUDE.md §9 위반 소지).
2. `_zone()`이 한국 밖에서 `경도/15`로 시간대를 추정 → DST 미반영.
3. 일출 날짜를 "시작 시각 12시 이상이면 다음날"로 단순 분기 → 낮 시작 등에서 오판 가능.
4. 날씨 Tool에 기온·구름량 없음 (CLAUDE.md §8 요구).
5. 4번째 API(Photon geocoding)가 사용되나 이용 조건이 기록되지 않음 (NF3007).

### 에셋 점검
- 11개 모두 존재. 배경 3종은 **최대 865×292** 저해상도(와이드 약 3:1) → 전체 화면 선명 배경 불가, 오버레이·블러·제한 폭으로만 사용.
- PNG 4종은 RGB(알파 없음) → 투명 배경 가정 금지. `status-icons.png`는 268×157에 아이콘 6개가 든 시트 → 기능 아이콘은 CSS/SVG로 새로 만드는 편이 낫다.
- 로고 SVG는 Georgia/Arial 시스템 폰트 사용 → Space Grotesk와 불일치 가능. 슬로건 표기가 CLAUDE.md와 구두점이 다르다.
- 실제로 열어 본 것은 background-main, status-icons, 로고뿐. 나머지는 UI 배치 시 확인 필요.

## 2. 요구사항 요약 (PDF 기준)

| 구분 | 내용 |
|---|---|
| 필수 | F3001~F3019 (Tool, Agent 흐름, 로깅, Raid 저장, FastAPI, 화면 2종, 실행 과정 표시) |
| 선택(심화) | F3020 이상 징후 / F3021 Planner·Worker / F3022 RAG / F3023 Google Calendar |
| UI/UX | 대화 화면 + 계획 관리 화면, 단계·Tool 호출·재계획 지점·처리 중·오류·키 누락 안내 |
| 외부 API | 3종 이상, 출처·이용 조건 기록 (NF3007) |
| 계산 | Tool 결과로 코드가 계산, 모르는 값은 지어내지 않고 **늦어도 시작해야 할 시각을 역산** |
| 예외 | NO_RUNTIME 제외, NO_RESULT, AMBIGUOUS, 키 누락, 같은 날 Raid 겹침(저장 허용 + 알림) |
| 비기능 | 키는 환경변수, 오류 상세 비노출, Tool 실패가 서비스 중단 금지, 재계획 상한(3회), 응답 지연 없음, 프론트/백엔드·Agent/Tool 파일 분리 |
| 로그 | 세션 단위 저장, 목록·상세·삭제만 (**수정 API 금지**), 수집·저장에 LLM 사용 금지 |

## 3. PDF ↔ CLAUDE.md 충돌·공백

| # | 항목 | 처리안 (승인 필요) |
|---|---|---|
| C1 | 백엔드: CLAUDE.md는 미정, PDF는 FastAPI 필수 | FastAPI 채택 |
| C2 | LLM: PDF 핵심, CLAUDE.md에 언급 없음 | Raid Setup 대화에 LLM Agent 매핑, 키는 백엔드 `.env`만 |
| C3 | 프론트 직접 호출 vs Tool 래핑(F3001) | 브라우저는 우리 백엔드만 호출 |
| C4 | `finish = start + runtime` vs 시작 시각 미지정 시 역산(F3008) | 둘 다 구현 |
| C5 | 판정 SUCCESS/CAUTION/FAILED, CAUTION 임계 미정 | 합집합, 임계값 별도 승인 |
| C6 | 로그: requestId/level vs session_id 단위·수정 금지 | session_id 기준 + requestId 병기, PUT/PATCH 없음 |
| C7 | System Monitor는 CLAUDE.md에만 존재 | Tool 계층에서 지표 수집 |
| C8 | Raid 겹침 감지는 PDF에만 존재 | 필수로 구현 |
| C9 | 날씨 필드 부족 | 기온·구름 추가, 계산 불사용 |
| C10 | Photon 미기록 | 이용 조건 기록 + 대체안 검토 |
| C11 | 용어 (계획=Raid, 로그=Mission Log) | UI는 CLAUDE.md 용어, API 경로는 plan/log 계열 |

## 4. 기능 구현 현황

| 요구사항 | 상태 |
|---|---|
| F3001~F3004 | 부분 (Tool·ok/error 형식·레지스트리 dict 있음, Agent 연동 없음) |
| F3005~F3019, NF 전반 | 미착수 |
| F3020~F3023 | 미선택 (권장: F3020, 근거는 DEVELOPMENT_PLAN) |
