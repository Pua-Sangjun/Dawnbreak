<script setup>
import { computed } from 'vue'
import { formatLogTime } from '../../utils/time'
import Panel from '../ui/Panel.vue'
import StatusBadge from '../ui/StatusBadge.vue'
import RequestBars from './RequestBars.vue'

// 외부 API 한 곳의 실측 상태. 상태 판정(healthy/degraded/down/insufficient)은 서버가 한 값이고 여기서는 보여 주기만 한다.
// 표본이 부족한(insufficient) API 는 상태를 단정하지 않는다.
const props = defineProps({ api: { type: Object, required: true } })

const NAMES = {
  tvmaze: ['TVMaze', '작품·에피소드 (Intel Database)'],
  'sunrise-sunset': ['Sunrise-Sunset', '일출 시각'],
  'open-meteo': ['Open-Meteo', '날씨 (참고 정보)'],
  photon: ['Photon', '도시 검색 (지오코딩)'],
}
const STATE = {
  healthy: { status: 'success', label: 'HEALTHY', tone: 'success' },
  degraded: { status: 'caution', label: 'DEGRADED', tone: 'gold' },
  down: { status: 'failed', label: 'DOWN', tone: 'danger' },
  insufficient: { status: 'idle', label: 'DATA 부족', tone: 'cyan' },
}

const meta = computed(() => NAMES[props.api.source] ?? [props.api.source, '외부 API'])
const state = computed(() => STATE[props.api.state] ?? STATE.insufficient)

const pct = (v) => (v == null ? '—' : `${Math.round(v * 1000) / 10}%`) // 40% · 66.7% (정수는 소수점 없이)
const ms = (v) => (v == null ? '—' : `${v}ms`)
const when = (iso) => (iso ? formatLogTime(iso) : '기록 없음')
const codeClass = (code) => (Number(code) < 400 ? 'ok' : Number(code) < 500 && Number(code) !== 429 ? 'client' : 'bad')
</script>

<template>
  <Panel :tone="state.tone" :title="meta[0]" :eyebrow="meta[1]">
    <template #actions><StatusBadge :status="state.status" :label="state.label" /></template>

    <p v-if="api.state === 'insufficient'" class="api__note">{{ api.reasons[0] }}</p>
    <ul v-else-if="api.reasons.length" class="api__reasons">
      <li v-for="r in api.reasons" :key="r">{{ r }}</li>
    </ul>

    <dl class="api__grid">
      <div><dt>실제 호출</dt><dd class="mono">{{ api.requests }}건</dd></div>
      <div><dt>성공률</dt><dd class="mono">{{ pct(api.success_rate) }}</dd></div>
      <div><dt>실패율</dt><dd class="mono">{{ pct(api.failure_rate) }}</dd></div>
      <div><dt>평균 응답</dt><dd class="mono">{{ ms(api.avg_ms) }}</dd></div>
      <div><dt>p95 응답</dt><dd class="mono">{{ api.p95_ms == null ? '표본 부족' : ms(api.p95_ms) }}</dd></div>
      <div><dt>사용 불가</dt><dd class="mono">{{ api.unavailable }}건</dd></div>
      <div><dt>최근 성공</dt><dd class="mono api__when">{{ when(api.last_success_at) }}</dd></div>
      <div><dt>최근 실패</dt><dd class="mono api__when">{{ when(api.last_failure_at) }}</dd></div>
    </dl>

    <ul v-if="Object.keys(api.status_codes).length" class="api__codes" aria-label="HTTP 상태 코드 분포">
      <li v-for="(count, code) in api.status_codes" :key="code" class="mono" :class="`api__code--${codeClass(code)}`">{{ code }} × {{ count }}</li>
    </ul>

    <RequestBars class="api__bars" :series="api.series" :label="`${meta[0]} 시간대별 호출 수`" :height="34" />
  </Panel>
</template>

<style scoped>
.api__note { margin-bottom: var(--s3); font-size: 13px; color: var(--text-dim); }
.api__reasons { display: grid; gap: 2px; margin-bottom: var(--s3); padding-left: var(--s4); list-style: disc; font-size: 13px; color: var(--warning); }
.api__grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s2) var(--s4); margin: 0 0 var(--s3); }
.api__grid dt { font-family: var(--font-mono); font-size: 10px; letter-spacing: 0.1em; color: var(--text-faint); }
.api__grid dd { margin: 0; font-size: 14px; }
.api__when { font-size: 12px !important; }
.api__codes { display: flex; flex-wrap: wrap; gap: var(--s2); margin-bottom: var(--s3); }
.api__codes li { padding: 2px 8px; border: 1px solid var(--line); border-radius: 999px; font-size: 11px; }
.api__code--ok { color: var(--success); border-color: color-mix(in srgb, var(--success) 40%, transparent) !important; }
.api__code--client { color: var(--warning); border-color: color-mix(in srgb, var(--warning) 40%, transparent) !important; }
.api__code--bad { color: var(--danger); border-color: color-mix(in srgb, var(--danger) 40%, transparent) !important; }
</style>
