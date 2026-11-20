<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { getMonitorSummary } from '../services/monitorApi'
import { formatLogTime } from '../utils/time'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import ApiStatusCard from '../components/monitor/ApiStatusCard.vue'
import RequestBars from '../components/monitor/RequestBars.vue'

// System Monitor: 서버가 api.request 이벤트를 집계한 '실측값'을 보여 준다 (추정값 없음, 서버 캐시 적중은 제외).
// 상태·이상 징후 판정은 모두 서버(monitor.py)가 한 값이고, 이 화면은 그리기만 한다.
const WINDOWS = [[1, '1시간'], [6, '6시간'], [24, '24시간'], [168, '7일']]
const REFRESH_MS = 30_000
const ORIGIN = { external_api: '외부 API', agent: 'Agent', llm: 'LLM' } // 이상 징후의 출처 구분
const AGENT_STATUS = { completed: '완료', needs_input: '추가 입력', failed: '실패', cancelled: '취소', timeout: '시간 초과' }

const hours = ref(24)
const summary = ref(null)
const loading = ref(true)
const error = ref(null)
const updatedAt = ref(null)
const auto = ref(true)

let seq = 0
let controller = null
let timer = null

async function load() {
  controller?.abort()
  controller = new AbortController()
  const mine = ++seq
  loading.value = true
  try {
    const data = await getMonitorSummary(hours.value, controller.signal)
    if (mine !== seq) return
    summary.value = data
    error.value = null
    updatedAt.value = new Date()
  } catch (e) {
    if (e.name === 'AbortError' || mine !== seq) return
    error.value = e // 이전 집계는 남겨 둔다 (오래된 값임을 '마지막 갱신' 시각으로 알 수 있다)
  } finally {
    if (mine === seq) loading.value = false
  }
}

function schedule() {
  clearInterval(timer)
  if (auto.value) timer = setInterval(() => !document.hidden && load(), REFRESH_MS)
}

watch(hours, load)
watch(auto, schedule)
onMounted(() => {
  load()
  schedule()
})
onUnmounted(() => {
  clearInterval(timer)
  controller?.abort()
})

const OVERALL = {
  ok: ['success', 'NOMINAL'],
  warning: ['caution', 'WARNING'],
  critical: ['failed', 'CRITICAL'],
  insufficient: ['idle', 'DATA 부족'],
}
const SEVERITY = { info: 'info', warn: 'caution', critical: 'failed' }
const overall = computed(() => OVERALL[summary.value?.overall] ?? OVERALL.insufficient)
const retention = computed(() => summary.value?.retention)
const usage = computed(() => (retention.value ? Math.min(100, (retention.value.events / retention.value.max_events) * 100) : 0))
const hasRequests = computed(() => (summary.value?.totals.requests ?? 0) > 0)
const peak = computed(() => Math.max(0, ...(summary.value?.hourly ?? []).map((h) => h.requests)))
const axisLabel = (iso) => new Date(iso).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', hourCycle: 'h23' }) // ko-KR 형식이 이미 '시'를 붙인다
</script>

<template>
  <div class="mon">
    <SectionHeader eyebrow="System Monitor" title="시스템 모니터" description="외부 API 호출을 서버가 실제로 기록한 값으로 집계합니다.">
      <template #actions>
        <Button variant="ghost" :loading="loading" @click="load">새로고침</Button>
      </template>
    </SectionHeader>

    <div class="mon__bar">
      <div class="mon__windows" role="group" aria-label="집계 기간">
        <button v-for="[h, label] in WINDOWS" :key="h" type="button" class="mon__win" :aria-pressed="hours === h" @click="hours = h">{{ label }}</button>
      </div>
      <label class="mon__auto"><input v-model="auto" type="checkbox" /> 자동 새로고침 (30초)</label>
      <p v-if="updatedAt" class="mon__updated mono">마지막 갱신 {{ formatLogTime(updatedAt.toISOString()) }}</p>
    </div>

    <LoadingIndicator v-if="loading && !summary" label="집계 불러오는 중…" />
    <ErrorState v-else-if="error && !summary" :message="error.message" @retry="load" />

    <template v-else-if="summary">
      <p v-if="error" class="mon__stale" role="alert">갱신하지 못했습니다 ({{ error.message }}) 아래 값은 마지막으로 받은 집계입니다.</p>

      <Panel :tone="summary.overall === 'critical' ? 'danger' : summary.overall === 'warning' ? 'gold' : summary.overall === 'ok' ? 'success' : 'cyan'" title="Overall" eyebrow="전체 상태">
        <div class="mon__overall">
          <StatusBadge :status="overall[0]" :label="overall[1]" />
          <p class="mono">{{ summary.window.hours === 168 ? '7일' : `${summary.window.hours}시간` }} 동안 실제 외부 호출 <strong>{{ summary.totals.requests }}</strong>건 · 실패 <strong>{{ summary.totals.failures }}</strong>건</p>
        </div>
        <p v-if="!hasRequests" class="mon__hint">이 기간에 기록된 외부 API 호출이 없습니다. 작품 검색이나 Raid 분석을 하면 여기에 쌓입니다.</p>
        <p class="mon__hint">{{ summary.definitions.measured_from }}. 성공 = {{ summary.definitions.success }}, 사용 불가 = {{ summary.definitions.unavailable }}. 호출이 {{ summary.definitions.min_samples }}건 미만이면 상태를 판단하지 않습니다.</p>
      </Panel>

      <SectionHeader eyebrow="APIs" title="외부 API 상태" />
      <div class="mon__apis">
        <ApiStatusCard v-for="a in summary.apis" :key="a.source" :api="a" />
      </div>

      <SectionHeader eyebrow="Traffic" title="시간대별 요청 추이" description="막대의 빨간 부분이 실패한 요청입니다. 시각은 이 브라우저의 시간대입니다." />
      <Panel>
        <RequestBars :series="summary.hourly" label="시간대별 전체 외부 호출 수" :height="120" />
        <div class="mon__axis mono" aria-hidden="true">
          <span>{{ axisLabel(summary.hourly[0].hour_start) }}</span>
          <span>가장 많은 시간대 {{ peak }}건</span>
          <span>{{ axisLabel(summary.hourly.at(-1).hour_start) }} (현재 시간대)</span>
        </div>
        <details class="mon__table">
          <summary>표로 보기</summary>
          <table>
            <thead><tr><th scope="col">시작 시각</th><th scope="col">요청</th><th scope="col">실패</th></tr></thead>
            <tbody>
              <tr v-for="h in summary.hourly" :key="h.hour_start"><td class="mono">{{ formatLogTime(h.hour_start) }}</td><td class="mono">{{ h.requests }}</td><td class="mono">{{ h.failures }}</td></tr>
            </tbody>
          </table>
        </details>
      </Panel>

      <SectionHeader eyebrow="Anomalies" title="이상 징후" />
      <div class="mon__two">
        <Panel title="감지됨" eyebrow="규칙 판정" :tone="summary.anomalies.length ? 'gold' : 'success'">
          <p v-if="!summary.anomalies.length" class="mon__none">판정 가능한 규칙에서 이상 징후가 없습니다.</p>
          <ul v-else class="mon__anoms">
            <li v-for="(a, i) in summary.anomalies" :key="i">
              <StatusBadge :status="SEVERITY[a.severity]" :label="a.severity.toUpperCase()" />
              <span v-if="ORIGIN[a.origin]" class="mon__origin mono">{{ ORIGIN[a.origin] }}</span>
              <span>{{ a.message }}</span>
            </li>
          </ul>
        </Panel>
        <Panel title="판정 불가" eyebrow="F3020 · 근거 이벤트 없음" tone="violet">
          <ul class="mon__na">
            <li v-for="r in summary.not_evaluable" :key="r.rule"><strong>{{ r.label }}</strong><span>{{ r.reason }}</span></li>
          </ul>
          <p class="mon__hint">근거가 없는 규칙은 "이상 없음"이 아니라 "판정 불가"로 표시합니다. {{ summary.diagnosis.reason }}</p>
        </Panel>
      </div>

      <SectionHeader eyebrow="Agent" title="Commander Console 실행" />
      <Panel v-if="summary.agent?.evaluable" title="Agent 실행 요약" eyebrow="agent.run.end · llm.call" tone="violet">
        <dl class="mon__agent">
          <div><dt>실행</dt><dd class="mono">{{ summary.agent.runs }}</dd></div>
          <div v-for="(n, s) in summary.agent.by_status" :key="s"><dt>{{ AGENT_STATUS[s] ?? s }}</dt><dd class="mono">{{ n }}</dd></div>
          <div><dt>재계획 합계</dt><dd class="mono">{{ summary.agent.replans_total }}</dd></div>
          <div><dt>Tool 호출</dt><dd class="mono">{{ summary.agent.tool_calls_total }}</dd></div>
          <div><dt>평균 소요</dt><dd class="mono">{{ summary.agent.avg_ms ?? '-' }}ms</dd></div>
          <div><dt>LLM 호출 · 실패</dt><dd class="mono">{{ summary.agent.llm.calls }} · {{ summary.agent.llm.failures }}</dd></div>
        </dl>
      </Panel>
      <Panel v-if="summary.agent?.evaluable && summary.agent.diagnoses?.length" title="원인 진단" eyebrow="LLM · 규칙 판정과 별개" tone="violet">
        <ul class="mon__na">
          <li v-for="d in summary.agent.diagnoses" :key="d.ts"><strong>{{ d.rules.join(', ') }}</strong><span>{{ d.status === 'ok' ? d.text : '진단 실패 (' + (d.error_code ?? '-') + ')' }}</span></li>
        </ul>
        <p class="mon__hint">진단은 이상으로 판정된 실행에만 붙고, 경고 수에는 포함되지 않습니다.</p>
      </Panel>
      <Panel v-else-if="!summary.agent?.evaluable" title="Agent 실행 없음" eyebrow="판정 불가" tone="violet">
        <p class="mon__none">이 기간에 Commander Console 실행이 없습니다. 실행 기록이 생기면 재계획·계획 외 Tool 호출 규칙을 판정합니다.</p>
      </Panel>

      <SectionHeader eyebrow="Errors" title="최근 오류" />
      <Panel>
        <p v-if="!summary.recent_errors.length" class="mon__none">이 기간에 실패한 호출이 없습니다.</p>
        <div v-else class="mon__scroll">
          <table class="mon__errs">
            <thead><tr><th scope="col">시각</th><th scope="col">API</th><th scope="col">상태</th><th scope="col">분류</th><th scope="col">응답</th><th scope="col">내용</th></tr></thead>
            <tbody>
              <tr v-for="(e, i) in summary.recent_errors" :key="i">
                <td class="mono">{{ formatLogTime(e.ts) }}</td>
                <td>{{ e.source }}</td>
                <td class="mono">{{ e.status ?? '—' }}</td>
                <td>{{ e.category === 'unavailable' ? '사용 불가' : '요청 오류' }}</td>
                <td class="mono">{{ e.duration_ms == null ? '—' : `${e.duration_ms}ms` }}</td>
                <td class="mono">{{ e.message }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Panel>

      <SectionHeader eyebrow="Retention" title="로그 보관" />
      <Panel v-if="retention">
        <div class="mon__ret">
          <div
            class="mon__meter"
            role="meter"
            aria-label="로그 이벤트 수"
            :aria-valuenow="retention.events"
            aria-valuemin="0"
            :aria-valuemax="retention.max_events"
          >
            <span :style="{ width: `${usage}%` }" />
          </div>
          <p class="mono">{{ retention.events.toLocaleString() }} / {{ retention.max_events.toLocaleString() }}건 · 보관 {{ retention.max_age_days }}일</p>
        </div>
        <p class="mon__hint">
          가장 오래된 기록 {{ retention.oldest_at ? formatLogTime(retention.oldest_at) : '없음' }} ·
          마지막 정리 {{ retention.last_prune ? `${formatLogTime(retention.last_prune.at)} (기간 ${retention.last_prune.deleted_by_age}건, 건수 ${retention.last_prune.deleted_by_count}건 삭제)` : '이번 서버 실행 중 기록 없음' }}.
          Raid 데이터는 정리 대상이 아닙니다.
        </p>
      </Panel>
    </template>
  </div>
</template>

<style scoped>
.mon { display: flex; flex-direction: column; gap: var(--s4); max-width: 1280px; }
.mon > .sec { margin-top: var(--s3); }
.mon__bar { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s4); }
.mon__windows { display: flex; gap: var(--s2); }
.mon__win { min-height: 36px; padding: 0 var(--s4); border: 1px solid var(--line); border-radius: var(--radius-sm); background: transparent; color: var(--text-dim); cursor: pointer; transition: color var(--dur-fast) var(--ease), border-color var(--dur) var(--ease), background-color var(--dur) var(--ease); }
.mon__win:hover { color: var(--text); border-color: var(--line-strong); }
.mon__win[aria-pressed='true'] { color: var(--cyan); border-color: var(--cyan); background: color-mix(in srgb, var(--cyan) 12%, transparent); }
.mon__auto { display: inline-flex; align-items: center; gap: var(--s2); font-size: 13px; color: var(--text-dim); cursor: pointer; }
.mon__auto input { width: 16px; height: 16px; accent-color: var(--cyan); }
.mon__updated { font-size: 12px; color: var(--text-faint); }
.mon__stale { padding: var(--s3); border: 1px solid color-mix(in srgb, var(--warning) 40%, transparent); border-radius: var(--radius-sm); font-size: 13px; color: var(--warning); }
.mon__overall { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s4); }
.mon__hint { margin-top: var(--s3); font-size: 12px; color: var(--text-faint); }
.mon__none { color: var(--text-dim); font-size: 14px; }
.mon__apis { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s5); }
.mon__two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s5); align-items: start; }
.mon__anoms { display: grid; gap: var(--s3); }
.mon__anoms li { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s3); font-size: 14px; }
.mon__na { display: grid; gap: var(--s3); }
.mon__na li { display: grid; gap: 2px; font-size: 14px; }
.mon__na span { color: var(--text-dim); font-size: 13px; }
.mon__axis { display: flex; justify-content: space-between; gap: var(--s3); margin-top: var(--s2); font-size: 11px; color: var(--text-faint); }
.mon__table { margin-top: var(--s3); font-size: 13px; color: var(--text-dim); }
.mon__table summary { cursor: pointer; }
.mon__table table { margin-top: var(--s2); width: 100%; max-height: 240px; display: block; overflow-y: auto; border-collapse: collapse; }
.mon__table th, .mon__table td, .mon__errs th, .mon__errs td { padding: 4px var(--s3); text-align: left; white-space: nowrap; }
.mon__scroll { overflow-x: auto; }
.mon__errs { width: 100%; border-collapse: collapse; font-size: 13px; }
.mon__errs th { font-family: var(--font-mono); font-size: 10px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-faint); border-bottom: 1px solid var(--line); }
.mon__errs tbody tr:nth-child(odd) { background: color-mix(in srgb, var(--void) 35%, transparent); }
.mon__ret { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s4); }
.mon__meter { flex: 1; min-width: 160px; height: 10px; border-radius: 999px; background: color-mix(in srgb, var(--panel) 80%, transparent); overflow: hidden; }
.mon__meter span { display: block; height: 100%; background: linear-gradient(90deg, var(--cyan), var(--violet)); transition: width var(--dur) var(--ease); }

@media (max-width: 1199.98px) {
  .mon__two { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 767.98px) {
  .mon__apis { grid-template-columns: minmax(0, 1fr); } /* API 카드는 태블릿까지 두 열, 모바일에서만 한 열 */
}
.mon__origin { padding: 1px 6px; border: 1px solid var(--line); border-radius: 4px; font-size: 10px; letter-spacing: 0.08em; color: var(--text-dim); }
.mon__agent { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: var(--s3) var(--s4); margin: 0; }
.mon__agent dt { font-family: var(--font-mono); font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-faint); }
.mon__agent dd { margin: 2px 0 0; font-size: 18px; }
</style>
