# DEVELOPMENT_PLAN

각 Phase는 끝날 때 보고(구현, 변경 파일, 의존성, 테스트, 결과, 알려진 문제, 승인 필요 사항, 다음 단계)하고 **승인 후에만** 다음으로 넘어간다.

| Phase | 내용 | 완료 기준 |
|---|---|---|
| 2 | 환경 확정: git init·`.gitignore`·`.env.example`, Python 버전 결정(3.14 호환 검증), Vite+Vue 스캐폴딩, API 약관·한도 문서 확인 → NF3007 기록 | 백엔드 `/docs`와 프론트 빈 화면이 함께 뜸 |
| 3 | 디자인 시스템: tokens.css, 폰트, Panel/Button/StatusBadge/상태 컴포넌트, 에셋 적용(해상도 대응) | 컴포넌트 갤러리에서 3개 뷰포트 확인 |
| 4 | 비즈니스 로직·API: `judge.py`, `get_dawn` 수정(ISO·IANA), 날씨 필드 확장, EventBus·LoggingAgent·SQLite, FastAPI 라우트, Raid CRUD+겹침 | pytest 통과, curl로 전 경로 확인 |
| 5 | 화면: Raid Setup, Raid Analysis, Raids, Mission Log | 대화→판정→저장→수정/삭제 end-to-end |
| 6 | Agent(LLM) 연동·재계획, 실행 타임라인, System Monitor, 애니메이션(reduced-motion), 선택한 심화 과제 | 대표 요청 5종 시나리오 기록 |
| 7 | QA: 비기능 체크(NF3001~7), 키 노출 점검, 반응형, 접근성, README·검증 문서 | PDF 4.9 체크리스트 통과 |

## 진행 상황 (2026-11-20)
- Phase 1(분석), 2(환경), 3(디자인 시스템): 완료.
- **Phase 4(API·비즈니스 로직)**: 완료. 단 Raid CRUD는 Phase 5로, `/api/monitor`는 Phase 6으로 이동했고 LLM/Agent는 GMS 키 대기. 자체 호스팅 폰트 적용. 상세는 `TECHNICAL_ARCHITECTURE.md` 13장.
- **Phase 5(화면 + Raid 저장·수정·삭제 + 겹침 감지)**: 완료. 자동 테스트 89개(백엔드), 브라우저 실사용 검증. 대화 화면(F3018)은 LLM이 필요해 미충족.
- **Phase 6(System Monitor · 로그 보관 · 세션 보안 · 초안 안전성 · 프론트 테스트)**: 완료. 백엔드 168개 · 프론트 모킹 125개 · 라이브 10개. 상세는 `TECHNICAL_ARCHITECTURE.md` 15장.
- (당시 기록) 다음 단계는 Phase 7(LLM/Agent 코어 + 대화 화면)과 Phase 8(심화·제출 문서)이었다. **Phase 7, 8, 8.1 은 모두 완료**됐고 진행 상황은 이 문서 아래의 'Phase 7 / Phase 8 / Phase 8.1 진행 상황'과 최종 감사 결과(`SUBMISSION_AUDIT.md`)를 본다.

## 승인 결과 (2026-11-20)
- 1번 FastAPI 별도 서버: **승인**.
- 2번 심화: "할 수 있는 것은 모두". F3020·F3021은 진행. **F3022는 2회차 Vector DB가 이 작업 폴더에 없어 입수 전까지 보류**, **F3023은 로컬 저장소 구현체까지 진행하고 Google Calendar 연동은 OAuth 자격증명(credentials) 제공 시 진행**.
- 3번 LLM: **GMS 키 사용**, `backend/.env`에 사용자가 직접 입력. `.env.example`은 준비됨.
- 4~9번: 응답이 없어 이 문서의 **권장안을 잠정 적용**(이의가 있으면 변경). 7번(git)은 `dawnbreak/`에서 초기화함.

## 승인 필요 항목 (원본, Phase 2 시작 전)
1. 백엔드: FastAPI 별도 서버 (권장).
2. 심화 과제: **F3020 권장** — System Monitor와 직접 연결되고, 규칙 기반이라 LLM 비용이 작다. F3022는 2회차 Vector DB가 이 폴더에 없어 입수 전까지 불가, F3023은 OAuth 설정 부담이 크다.
3. LLM 사용 범위(요청 분석·재시도 판단·최종 응답)와 키 없을 때의 대체 동작(가짜 모델, 명시 표기).
4. CAUTION 임계값(제안 30분), 낮 시작 처리(제안: 경고 후 다음 일출 기준).
5. 시간대 소스(제안: Open-Meteo `timezone=auto`), Photon 유지/교체.
6. 폰트 소스(self-host / CDN), Pinia·Vitest 도입 여부.
7. git 저장소 초기화와 `.gitignore`.
8. 에셋 해상도 대응(배경은 오버레이·블러 장식용으로 제한할지).
9. 런타임이 null인 에피소드의 `averageRuntime` 추정 사용 여부 (기본: 사용 안 함, NO_RUNTIME 제외).

## 위험 요소
| 위험 | 대응 |
|---|---|
| Python 3.14 × PDF 지정 라이브러리 버전 호환 미검증 | Phase 2 첫 작업으로 venv 설치 검증, 필요 시 3.12/3.13 |
| API 한도·약관 미검증 | 공식 문서 확인 후 NF3007에 기록, 서버 캐시 |
| 에셋 저해상도 | 장식 레이어로 제한, 필요 시 대체안 제시 |
| 시간대·DST 오판 | judge.py 단위 테스트 우선 |
| LLM 키/모델 접근 (GMS) 가용성 미확인 | Phase 2에서 1회 호출 확인, 불가 시 가짜 모델 |
| 기존 tools.py 문제 4건 | Phase 4에서 수정 |

## Phase 7 진행 상황

- [x] LangGraph Agent (ANALYZE→PLAN→EXECUTE→JUDGE→RESPOND, 재계획 3회 상한), `/api/chat`, Commander Console UI
- [x] Agent 이벤트·Monitor F3020 규칙(재계획 과다·계획 외 Tool·반복 호출), 장애 출처 구분
- [x] 테스트: 백엔드 238(+실제 GMS 10, 기본 건너뜀), 프론트 160, 실제 브라우저 1440/768/375
- [x] (Phase 8 에서 완료) Console → Raid Setup 초안 이어쓰기, F3021, LLM 진단

## Phase 8 진행 상황

- [x] P0: 실제 GMS 실패 추적 체계(JSONL·JUnit·반복 점검), 재현된 실패의 원인(검증 결함) 수정. 최초 실패 1건의 정체는 미확인
- [x] Console → Raid Setup 연결(신규 모드로만 시작, 서버가 판정 재계산)
- [x] F3021 Planner/Worker/로깅 Agent 분리 + 전후 비교, F3020 LLM 진단
- [x] 대화 맥락 영속화(조건만, SQLite, 7일)
- [x] F3023 로컬 구현체(Google 구현체는 자격 증명 없어 미구현)
- [x] 제출 문서: README, REQUIREMENTS, AGENT_DESIGN, TOOLS, API, VERIFICATION(+시나리오·로그 샘플), 셀프체크리스트_작성본.xlsx
- [ ] 미구현: F3022(2회차 Vector DB 필요), F3019 의 재계획 지점 표시(부분), 일정 등록 화면 버튼
- [ ] 사용자 확인 필요: 체크리스트의 작성자·점검자·일시, NF3005(응답 시간) 합격 여부, 제출 전 외부 API 약관 원문 재확인

## Phase 8.1 진행 상황

- [x] F3019 재계획 지점 표시(실행 타임라인), 취소·재시도 UX 결함 수정
- [x] 체크리스트 증빙: 스크린샷 20장, Tool 호출·그래프·테스트·네트워크 증빙, EVIDENCE.md 색인
- [x] 검증 기반 재구성 규칙 변경, 제외 사유 응답, 병렬 작업 묶음(응답 시간 −24%)
- [x] 외부 API 약관 출처·확인일 기록(원문 전체 대조는 검토 필요)
- [ ] 미구현/미확인: F3022(선택하지 않음), F3023 Google 연동, 실기기 터치·스크린리더·Chromium 외 브라우저
