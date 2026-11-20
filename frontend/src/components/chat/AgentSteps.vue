<script setup>
import { computed } from 'vue'
import Panel from '../ui/Panel.vue'

// 서버가 기록한 실행 상태(steps · tool_calls · replans · timeline)를 그대로 보여 준다. 시간 기반 가짜 진행 표시는 없다.
// timeline 은 서버가 실제로 일어난 순서대로 남긴 기록이다. 재계획이나 차단이 있었던 실행에서만 이 순서를 그대로 펼쳐 보여 주고,
// 정상 실행은 기존의 간결한 단계 목록만 보여 준다. timeline 이 없는 응답(이전 형식)도 기존 표시로 동작한다.
const props = defineProps({ run: { type: Object, required: true } })

const timeline = computed(() => props.run.timeline ?? [])
const showFlow = computed(() => timeline.value.some((e) => ['replan', 'guard', 'constraint', 'alternatives'].includes(e.kind)))
const attemptsOf = computed(() => {
  const n = {}
  for (const e of timeline.value) if (e.kind === 'step') n[e.name] = Math.max(n[e.name] ?? 0, e.attempt)
  return n
})
const TOOL_STATE = { running: '호출 중', ok: '성공', failed: '실패', reused: '재사용', interrupted: '중단됨' }
const GUARD = { replan_limit: '재계획 상한 도달 — 더 시도하지 않고 종료', unplanned_tool: '계획에 없던 Tool 호출을 차단', duplicate_call: '같은 입력의 반복 호출을 차단', tool_budget: 'Tool 호출 한도 초과로 중단', fixed_arg_change: '고정 인자 변경 시도를 거부', bad_args: '잘못된 입력을 차단' }
const END_TEXT = { REPLAN_LIMIT: '재계획 상한에 도달해 종료되었습니다', UNPLANNED_TOOL: '계획 외 Tool 호출로 중단되었습니다', TOOL_BUDGET: 'Tool 호출 한도를 넘어 중단되었습니다', TIMEOUT: '시간 초과로 종료되었습니다', CANCELLED: '취소되었습니다' }
const stepLabel = (e) => `${LABEL[e.name]}${(attemptsOf.value[e.name] ?? 1) > 1 ? ` #${e.attempt}` : ''}`

// 진행 중이면 지금 하고 있는 일 (서버가 기록한 '호출 중' Tool, 없으면 실행 중인 단계)
const current = computed(() => {
  if (props.run.status !== 'running' && props.run.status !== 'queued') return null
  const tools = timeline.value.filter((e) => e.kind === 'tool' && e.status === 'running').map((e) => e.tool)
  if (tools.length) return `${tools.join(', ')} 호출 중`
  const step = [...timeline.value].reverse().find((e) => e.kind === 'step' && e.status === 'running')
  return step ? `${LABEL[step.name]} 진행 중` : null
})
// 재계획 줄의 설명: 이유 · 원인 Tool 과 실패 코드 · 직전 단계 (문자열로 만들어 공백이 항상 유지되게 한다)
const replanDetail = (e) =>
  [REASON[e.reason] ?? e.reason, [e.tool && e.tool !== '-' ? e.tool : null, e.code].filter(Boolean).join(' '), e.after ? `${LABEL[e.after]} 뒤` : null].filter(Boolean).join(' · ')
const endNote = computed(() => (props.run.error ? END_TEXT[props.run.error.code] ?? null : null))

const LABEL = { analyze: 'ANALYZE', plan: 'PLAN', execute: 'EXECUTE', judge: 'JUDGE', respond: 'RESPOND' }
const HINT = { analyze: '요청 분석', plan: '실행 계획', execute: 'Tool 실행', judge: '일출 판정', respond: '답변 작성' }
const MARK = { pending: '○', running: '◐', done: '✓', failed: '✕', skipped: '–', interrupted: '■' }
const STATE_TEXT = { pending: '대기', running: '진행 중', done: '완료', failed: '실패', skipped: '건너뜀', interrupted: '중단됨' }
const REASON = { constraint_unsatisfied: '제약 불충족 → 대안 후보 탐색', upstream_error: '외부 서비스 오류', no_result_next_query: '결과 없음 → 다른 검색어', verify_repeated_tool_call: '검증: 같은 호출 반복', verify_excessive_replanning: '검증: 재계획 과다', verify_unplanned_tool_call: '검증: 계획 외 Tool 호출' }
const RULE = { repeated_tool_call: '같은 Tool·같은 입력 반복 호출', excessive_replanning: '재계획 과다', unplanned_tool_call: '계획에 없던 Tool 호출' }
const ALT_KIND = { earlier_start: '시작 시각 앞당기기', fewer_episodes: '회차 줄이기', other_date: '날짜 변경' }
const CHECK = { ok: '이상 없음', anomaly: '이상 징후', not_evaluable: '판정 불가' }
</script>

<template>
  <Panel title="Agent Run" eyebrow="실시간 단계" tone="violet" class="steps">
    <p v-if="current" class="steps__now" role="status"><span class="steps__pulse" aria-hidden="true" />지금: <strong class="mono">{{ current }}</strong></p>

    <ol v-if="showFlow" class="flow" aria-label="실행 흐름 (서버가 기록한 순서)">
      <template v-for="e in timeline" :key="e.seq">
        <li v-if="e.kind === 'step'" class="flow__item flow__step" :class="`flow__item--${e.status}`">
          <span class="flow__mark mono" aria-hidden="true">{{ MARK[e.status] }}</span>
          <span><strong class="mono">{{ stepLabel(e) }}</strong> <small>{{ STATE_TEXT[e.status] }}<template v-if="e.duration_ms != null"> · {{ e.duration_ms }}ms</template><template v-if="e.summary"> · {{ e.summary }}</template></small></span>
        </li>
        <li v-else-if="e.kind === 'tool'" class="flow__item flow__tool" :class="`flow__tool--${e.status}`">
          <span class="flow__mark mono" aria-hidden="true">{{ e.status === 'ok' ? '✓' : e.status === 'failed' ? '✕' : e.status === 'reused' ? '↺' : e.status === 'interrupted' ? '■' : '◐' }}</span>
          <span><span class="mono">{{ e.tool }}</span> <small>{{ TOOL_STATE[e.status] }}<template v-if="e.code"> · {{ e.code }}</template><template v-if="e.duration_ms != null && e.status !== 'reused'"> · {{ e.duration_ms }}ms</template></small></span>
        </li>
        <li v-else-if="e.kind === 'replan'" class="flow__item flow__replan">
          <span class="flow__mark mono" aria-hidden="true">↻</span>
          <span><strong class="mono">REPLAN #{{ e.n }}/3</strong> <small>{{ replanDetail(e) }}</small></span>
        </li>
        <li v-else-if="e.kind === 'constraint'" class="flow__item flow__constraint">
          <span class="flow__mark mono" aria-hidden="true">⚠</span>
          <span><strong class="mono">CONSTRAINT_UNSATISFIED</strong> <small>일출 전에 끝나지 않음 · 일출을 {{ e.shortfall_min }}분 넘김 (Sunrise Breach)</small></span>
        </li>
        <li v-else-if="e.kind === 'alternatives'" class="flow__item flow__alt">
          <span class="flow__mark mono" aria-hidden="true">◈</span>
          <span>
            <strong>대안 {{ e.count }}개 검증</strong>
            <small v-if="e.count"> · 판정 {{ e.verdicts.join(', ') }} · 채택 0 (사용자가 고를 때 반영)</small>
            <small v-else-if="e.blocked"> · 탐색하지 못함: 재계획 상한</small>
            <small v-else> · 맞는 대안 없음</small>
            <small class="flow__searched"> · 탐색 범위: <template v-for="(s, i) in e.searched" :key="s.kind">{{ i ? ', ' : '' }}{{ ALT_KIND[s.kind] }}({{ s.explored ? '탐색' : s.reason === 'locked' ? '잠금' : '제외' }})</template></small>
          </span>
        </li>
        <li v-else-if="e.kind === 'guard'" class="flow__item flow__guard">
          <span class="flow__mark mono" aria-hidden="true">■</span>
          <span><strong>{{ GUARD[e.guard] ?? e.guard }}</strong><small v-if="e.tool"> · <span class="mono">{{ e.tool }}</span></small></span>
        </li>
        <li v-else-if="e.kind === 'verify' && e.status !== 'ok'" class="flow__item flow__verify">
          <span class="flow__mark mono" aria-hidden="true">◇</span>
          <span><strong class="mono">로깅 Agent 검증</strong> <small>{{ CHECK[e.status] ?? e.status }}<template v-if="e.rules.length"> · {{ e.rules.map((r) => RULE[r] ?? r).join(', ') }}</template></small></span>
        </li>
      </template>
      <li v-if="endNote" class="flow__item flow__end"><span class="flow__mark mono" aria-hidden="true">■</span><span><strong>{{ endNote }}</strong></span></li>
    </ol>

    <ol v-else class="steps__list" aria-label="Agent 실행 단계">
      <li v-for="s in run.steps" :key="s.name" class="steps__item" :class="`steps__item--${s.status}`">
        <span class="steps__mark mono" aria-hidden="true">{{ MARK[s.status] }}</span>
        <span class="steps__name">
          <strong class="mono">{{ LABEL[s.name] }}</strong>
          <small>{{ HINT[s.name] }}<template v-if="s.summary"> · {{ s.summary }}</template></small>
        </span>
        <span class="steps__meta mono">
          <span class="steps__state">{{ STATE_TEXT[s.status] }}</span>
          <span v-if="s.attempts > 1">×{{ s.attempts }}</span>
          <span v-if="s.duration_ms != null">{{ s.duration_ms }}ms</span>
        </span>
      </li>
    </ol>

    <section v-if="run.replans.length && !showFlow" class="steps__sec" aria-label="재계획">
      <h3 class="mono">재계획 {{ run.replans.length }}/3</h3>
      <ul>
        <li v-for="r in run.replans" :key="r.n"><span class="mono">#{{ r.n }}</span> {{ r.tool }} — {{ REASON[r.reason] ?? r.reason }}</li>
      </ul>
    </section>

    <section v-if="run.inspection" class="steps__sec" aria-label="로깅 Agent 검증">
      <h3 class="mono">로깅 Agent 검증 · {{ CHECK[run.inspection.status] ?? run.inspection.status }}</h3>
      <ul v-if="run.inspection.findings.length">
        <li v-for="f in run.inspection.findings" :key="f.rule + f.tool" class="steps__finding">{{ RULE[f.rule] ?? f.rule }}<span v-if="f.tool" class="mono"> · {{ f.tool }}</span></li>
      </ul>
      <p v-else-if="run.inspection.reason" class="steps__note">{{ run.inspection.reason }}</p>
      <p v-if="run.diagnosis" class="steps__diag">
        <strong class="mono">원인 진단 (LLM · 참고용, 판정과 별개)</strong>
        <span v-if="run.diagnosis.status === 'ok'">{{ run.diagnosis.text }}</span>
        <span v-else>진단을 가져오지 못했습니다. 위의 규칙 판정은 그대로입니다.</span>
      </p>
    </section>

    <section v-if="run.tool_calls.length" class="steps__sec" aria-label="Tool 호출">
      <h3 class="mono">Tool 호출 {{ run.tool_calls.length }}</h3>
      <ul>
        <li v-for="(t, i) in run.tool_calls" :key="i" class="steps__tool">
          <span class="mono">{{ t.tool }}</span>
          <span class="mono" :class="t.ok ? 'steps__ok' : 'steps__bad'">{{ t.reused ? '재사용' : t.ok ? 'OK' : t.code }}</span>
          <span v-if="!t.reused" class="mono steps__ms">{{ t.duration_ms }}ms</span>
        </li>
      </ul>
    </section>
  </Panel>
</template>

<style scoped>
.steps__list { display: grid; gap: var(--s2); margin: 0; padding: 0; list-style: none; }
.steps__item { display: grid; grid-template-columns: 22px minmax(0, 1fr) auto; align-items: center; gap: var(--s3); padding: var(--s2) var(--s3); border: 1px solid var(--line); border-radius: var(--radius-sm); }
.steps__item--running { border-color: var(--cyan); box-shadow: 0 0 14px -6px var(--cyan); }
.steps__item--done .steps__mark { color: var(--success); }
.steps__item--failed { border-color: color-mix(in srgb, var(--danger) 55%, transparent); }
.steps__item--failed .steps__mark { color: var(--danger); }
.steps__item--skipped, .steps__item--pending { color: var(--text-faint); }
.steps__item--interrupted { border-color: color-mix(in srgb, var(--warning) 55%, transparent); }
.steps__item--interrupted .steps__mark { color: var(--warning); }
.steps__item--running .steps__mark { color: var(--cyan); animation: steps-spin 1.1s linear infinite; display: inline-block; }
.steps__name { display: grid; min-width: 0; }
.steps__name strong { font-size: 12px; letter-spacing: 0.1em; }
.steps__name small { font-size: 12px; color: var(--text-dim); overflow-wrap: anywhere; }
.steps__meta { display: flex; gap: var(--s2); font-size: 11px; color: var(--text-faint); white-space: nowrap; }
.steps__sec { margin-top: var(--s4); }
.steps__sec h3 { margin: 0 0 var(--s2); font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-faint); }
.steps__sec ul { display: grid; gap: var(--s1); margin: 0; padding: 0; list-style: none; font-size: 13px; color: var(--text-dim); }
.steps__finding { color: var(--warning); }
.steps__note { margin: 0; font-size: 13px; color: var(--text-faint); }
.steps__diag { display: grid; gap: var(--s1); margin: var(--s3) 0 0; padding: var(--s3); border: 1px dashed var(--line); border-radius: var(--radius-sm); font-size: 13px; color: var(--text-dim); }
.steps__diag strong { font-size: 11px; color: var(--violet); letter-spacing: 0.06em; }
.steps__now { display: flex; align-items: center; gap: var(--s2); margin: 0 0 var(--s3); padding: var(--s2) var(--s3); border: 1px solid color-mix(in srgb, var(--cyan) 45%, transparent); border-radius: var(--radius-sm); font-size: 13px; color: var(--text-dim); }
.steps__pulse { width: 8px; height: 8px; border-radius: 50%; background: var(--cyan); animation: steps-pulse 1.2s ease-in-out infinite; }
.flow { position: relative; display: grid; gap: var(--s1); margin: 0; padding: 0 0 0 var(--s3); list-style: none; border-left: 1px solid var(--line); }
.flow__item { display: grid; grid-template-columns: 18px minmax(0, 1fr); gap: var(--s2); align-items: start; padding: 2px 0; font-size: 13px; overflow-wrap: anywhere; }
.flow__item small { color: var(--text-dim); font-size: 12px; }
.flow__step { margin-top: var(--s2); }
.flow__step strong { font-size: 12px; letter-spacing: 0.1em; }
.flow__item--done .flow__mark { color: var(--success); }
.flow__item--failed .flow__mark { color: var(--danger); }
.flow__item--running .flow__mark { color: var(--cyan); }
.flow__item--skipped, .flow__item--pending { color: var(--text-faint); }
.flow__tool { margin-left: var(--s4); color: var(--text-dim); }
.flow__tool--ok .flow__mark { color: var(--success); }
.flow__tool--failed .flow__mark, .flow__tool--failed { color: var(--danger); }
.flow__tool--reused .flow__mark { color: var(--violet); }
.flow__replan { margin: var(--s2) 0; padding: var(--s2) var(--s3); border: 1px solid color-mix(in srgb, var(--warning) 55%, transparent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--warning) 9%, transparent); color: var(--warning); }
.flow__replan small { color: var(--text); }
.flow__guard, .flow__end { margin: var(--s2) 0; padding: var(--s2) var(--s3); border: 1px solid color-mix(in srgb, var(--danger) 55%, transparent); border-radius: var(--radius-sm); color: var(--danger); }
.flow__constraint { margin: var(--s2) 0; color: var(--warning); }
.flow__constraint small { color: var(--text); }
.flow__alt { margin: var(--s2) 0; color: var(--violet); }
.flow__searched { display: block; }
.flow__verify { color: var(--violet); }
.steps__tool { display: flex; gap: var(--s3); flex-wrap: wrap; }
.steps__ok { color: var(--success); }
.steps__bad { color: var(--danger); }
.steps__ms { color: var(--text-faint); }
@keyframes steps-spin { to { transform: rotate(360deg); } }
@keyframes steps-pulse { 50% { opacity: 0.25; } }
@media (prefers-reduced-motion: reduce) {
  .steps__item--running .steps__mark { animation: none; }
  .steps__pulse { animation: none; }
}
</style>
