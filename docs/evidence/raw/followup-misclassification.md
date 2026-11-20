# 감사 중 실제 GMS 에서 재현된 실패 (후속 질문 오분류)

- 실패한 테스트: `tests/live/test_gms_live.py::test_followup_conversation_with_real_llm` (최종 실행 12개 중 1개 실패, 재실행에서는 통과 — 최초 실패를 덮지 않기 위해 두 결과를 모두 보관: `live-gms-junit-audit-FIRST-RUN-1-failure.xml`, `live-gms-junit-audit-rerun-informational.xml`)
- 예외: `TypeError: 'NoneType' object is not subscriptable` — 두 번째 응답의 `card.draft` 가 `None`
- 같은 시나리오를 실제 GMS 로 14회 반복: **1회 재현(약 7%)**
- 재현된 입력: 첫 요청 `2026-11-20 서울에서 Stranger Things season 1 episodes 1-3 을 23:00 에 시작하면?` 뒤의 후속 질문 `그럼 02:00 에 시작하면 어때?`
- 그때의 LLM 분석 출력(원본 요약): `intent="unsupported"`, `start="02:00"`(근거 인용 "02:00" 있음), `intent_reason="특정 작품/시즌/회차 계획 없이 단순히 시작 시각만 묻거나 제안하는 표현이라 plan_raid/ask_info로 분류하기 어려움."`
- 결과: P0 에서 넣은 규칙(실행 불가 의도의 슬롯은 버림)이 `start` 를 버려서 조건이 갱신되지 않았고, 응답은 범위 안내 문구였다.
- 원인: ANALYZE 가 **이전 대화의 조건 없이 현재 문장만** 보고 의도를 분류한다. 조건 하나만 바꾸는 짧은 후속 질문이 모호하게 보일 수 있다.
- 상태: **미해결(코드를 바꾸지 않음).** 제안: 분석 요청에 이전 조건 요약을 함께 넘기고 "이전 조건이 있으면 조건 변경 요청은 plan_raid 로 분류"를 지시한다. 고치면 실제 GMS 반복 점검을 다시 해야 한다.
