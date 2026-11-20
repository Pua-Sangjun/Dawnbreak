<script setup>
import { computed } from 'vue'
import { formatDateTime, formatDuration, toMs } from '../../utils/time'
import Panel from '../ui/Panel.vue'
import StatusBadge from '../ui/StatusBadge.vue'
import Countdown from '../ui/Countdown.vue'
import LoadingIndicator from '../ui/LoadingIndicator.vue'
import EmptyState from '../ui/EmptyState.vue'
import ErrorState from '../ui/ErrorState.vue'

// 판정 결과 표시. 모든 숫자·판정은 서버(judge.py)가 계산한 값이고, 이 컴포넌트는 보여 주기만 한다.
const props = defineProps({
  result: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  error: { type: Object, default: null },
})

const STATUS = { SUCCESS: 'success', CAUTION: 'caution', FAILED: 'failed' }
const TONE = { SUCCESS: 'success', CAUTION: 'gold', FAILED: 'danger' }

const r = computed(() => props.result)
const tz = computed(() => r.value?.place.tz)
const status = computed(() => STATUS[r.value?.verdict] ?? 'idle')
const tone = computed(() => TONE[r.value?.verdict] ?? 'cyan')
const at = (iso) => formatDateTime(iso, tz.value)
// 결과가 바뀔 때마다 평가한다. 이미 지난 일출에는 카운트다운을 보여 주지 않는다.
const sunriseAhead = computed(() => (r.value ? toMs(r.value.sunrise_at) > Date.now() : false))

const headline = computed(() => {
  const v = r.value
  if (!v) return ''
  if (v.verdict === 'SUCCESS') return `일출 전에 Raid Cleared 가능 — 여유 ${formatDuration(v.buffer_min)}`
  if (v.verdict === 'CAUTION') return `가능하지만 여유가 ${v.caution_min}분 미만입니다 — 여유 ${formatDuration(v.buffer_min)}`
  if (v.verdict === 'FAILED') return `Sunrise Breach — 일출을 ${formatDuration(v.buffer_min)} 넘깁니다`
  return `시작 시각을 정하면 판정합니다 — 늦어도 ${at(v.latest_start_at)}에는 시작해야 합니다`
})

const WARNINGS = {
  DAYTIME_START: '낮에 시작하는 Raid입니다. 마감은 시작 이후 첫 일출(다음 날 아침)입니다.',
  START_AMBIGUOUS: '일광절약시간 전환으로 이 시각이 두 번 옵니다. 먼저 오는 쪽으로 계산했습니다.',
}
const notes = computed(() => {
  const out = (r.value?.warnings ?? []).filter((w) => WARNINGS[w]).map((w) => WARNINGS[w])
  const n = r.value?.excluded.length
  if (n) out.push(`러닝타임을 알 수 없는 에피소드 ${n}편은 계산에서 제외했습니다.`)
  return out
})
</script>

<template>
  <Panel class="vc" :class="{ 'vc--busy': loading && result }" :tone="tone" title="Raid Analysis" eyebrow="Verdict">
    <LoadingIndicator v-if="loading && !result" label="일출과 러닝타임 계산 중…" />
    <ErrorState v-else-if="error" title="판정하지 못했습니다" :message="error.message" :retryable="false" />
    <EmptyState v-else-if="!result" title="판정 대기" description="작품, 에피소드, 도시, 시작 시각을 정하면 자동으로 계산합니다." />

    <div v-else class="vc__body" aria-live="polite">
      <div class="vc__head">
        <StatusBadge :status="status" />
        <span v-if="loading" class="vc__busy mono">재계산 중…</span>
      </div>
      <p class="vc__headline">{{ headline }}</p>

      <dl class="vc__grid">
        <div v-if="r.start_at"><dt>시작</dt><dd class="mono">{{ at(r.start_at) }}</dd></div>
        <div v-if="r.finish_at"><dt>예상 종료</dt><dd class="mono">{{ at(r.finish_at) }}</dd></div>
        <div><dt>다음 일출</dt><dd class="mono vc__sun">{{ at(r.sunrise_at) }}</dd></div>
        <div v-if="r.time_to_sunrise_min != null"><dt>시작 기준 일출까지</dt><dd class="mono">{{ formatDuration(r.time_to_sunrise_min) }}</dd></div>
        <div><dt>총 러닝타임</dt><dd class="mono">{{ formatDuration(r.total_runtime_min) }} · {{ r.episode_count }}편</dd></div>
        <div><dt>시작 가능 최종 시각</dt><dd class="mono">{{ at(r.latest_start_at) }}</dd></div>
        <div><dt>여유 있게 끝내려면</dt><dd class="mono">{{ at(r.safe_start_at) }} 이전</dd></div>
        <div><dt>도시 · 시간대</dt><dd>{{ r.place.resolved_name }} <small class="mono">{{ r.place.tz }}</small></dd></div>
      </dl>

      <Countdown v-if="sunriseAhead" :target="r.sunrise_at" label="SUNRISE T-MINUS (지금 기준)" />
      <p v-else class="vc__past mono">이 일출은 이미 지났습니다 (과거 날짜의 Raid)</p>

      <ul v-if="notes.length" class="vc__notes">
        <li v-for="n in notes" :key="n">{{ n }}</li>
      </ul>
    </div>
  </Panel>
</template>

<style scoped>
.vc--busy .vc__body { opacity: 0.6; transition: opacity var(--dur) var(--ease); }
.vc__body { display: flex; flex-direction: column; gap: var(--s4); transition: opacity var(--dur) var(--ease); }
.vc__head { display: flex; align-items: center; gap: var(--s3); }
.vc__busy { font-size: 12px; color: var(--cyan); }
.vc__headline { font-family: var(--font-head); font-size: 18px; font-weight: 700; line-height: 1.4; }
.vc__grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s3) var(--s4); margin: 0; }
.vc__grid dt { font-family: var(--font-mono); font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-faint); }
.vc__grid dd { margin: 2px 0 0; font-size: 14px; }
.vc__grid small { color: var(--text-faint); font-size: 11px; }
.vc__sun { color: var(--gold); }
.vc__past { font-size: 12px; color: var(--text-faint); }
.vc__notes { display: grid; gap: var(--s2); padding: var(--s3); border: 1px solid color-mix(in srgb, var(--warning) 40%, transparent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--warning) 8%, transparent); font-size: 13px; color: var(--text-dim); }

@media (max-width: 767.98px) {
  .vc__grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
