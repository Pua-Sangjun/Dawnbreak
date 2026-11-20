<script setup>
import { onUnmounted, ref, watch } from 'vue'
import { getWeather } from '../../services/raidApi'
import Panel from '../ui/Panel.vue'
import LoadingIndicator from '../ui/LoadingIndicator.vue'
import SourceCredit from '../ui/SourceCredit.vue'

// 시작 시각의 날씨. 레이드 판정과 완전히 별개로 조회하며, 실패해도 판정에는 영향이 없다.
const props = defineProps({
  place: { type: Object, default: null }, // { name, lat, lon }
  date: { type: String, default: '' },
  start: { type: String, default: '' }, // HH:MM
})

const data = ref(null)
const loading = ref(false)
const error = ref(null)

let timer = null
let controller = null
let seq = 0

async function load() {
  controller?.abort()
  const mine = ++seq
  if (!props.place || !props.date || !props.start) {
    data.value = null
    error.value = null
    loading.value = false
    return
  }
  controller = new AbortController()
  loading.value = true
  try {
    const result = await getWeather(
      { area: props.place.name, lat: props.place.lat, lon: props.place.lon, date: props.date, hour: Number(props.start.slice(0, 2)) },
      controller.signal,
    )
    if (mine !== seq) return
    data.value = result
    error.value = null
  } catch (e) {
    if (e.name === 'AbortError' || mine !== seq) return
    data.value = null
    error.value = e
  } finally {
    if (mine === seq) loading.value = false
  }
}

watch(
  () => [props.place?.lat, props.place?.lon, props.date, props.start?.slice(0, 2)],
  () => {
    clearTimeout(timer)
    // 디바운스로 기다리는 동안에도 입력이 유효하면 '정하면 보여 줍니다' 대신 로딩을 보여 준다
    if (props.place && props.date && props.start) loading.value = true
    timer = setTimeout(load, 500)
  },
  { immediate: true },
)
onUnmounted(() => {
  clearTimeout(timer)
  controller?.abort()
})

const fmt = (v, unit) => (v == null ? '정보 없음' : `${v}${unit}`)
</script>

<template>
  <Panel title="Weather" eyebrow="참고 정보" tone="cyan">
    <LoadingIndicator v-if="loading" label="날씨 조회 중…" />
    <p v-else-if="error" class="wx__msg" role="status">
      날씨 정보를 가져오지 못했습니다 ({{ error.message }}) <strong>레이드 판정에는 영향이 없습니다.</strong>
    </p>
    <p v-else-if="!data" class="wx__msg">도시와 시작 시각을 정하면 그 시각의 날씨를 보여 줍니다.</p>
    <div v-else>
      <p class="wx__cond">{{ data.condition ?? '날씨 상태 정보 없음' }} <small class="mono">{{ data.date }} {{ String(data.hour).padStart(2, '0') }}시 · 현지</small></p>
      <dl class="wx__grid">
        <div><dt>기온</dt><dd class="mono">{{ fmt(data.temperature_c, '°C') }}</dd></div>
        <div><dt>강수량</dt><dd class="mono">{{ fmt(data.precipitation_mm, 'mm') }}</dd></div>
        <div><dt>구름</dt><dd class="mono">{{ fmt(data.cloud_cover_pct, '%') }}</dd></div>
        <div><dt>강수 확률</dt><dd class="mono">{{ fmt(data.precip_probability, '%') }}</dd></div>
      </dl>
      <p class="wx__note">날씨는 참고용이며 판정과 일출 계산에 쓰이지 않습니다.</p>
      <SourceCredit source="weather" />
    </div>
  </Panel>
</template>

<style scoped>
.wx__msg { color: var(--text-dim); font-size: 14px; }
.wx__msg strong { color: var(--text); }
.wx__cond { font-family: var(--font-head); font-size: 18px; font-weight: 700; margin-bottom: var(--s3); }
.wx__cond small { margin-left: var(--s2); font-family: var(--font-mono); font-size: 11px; font-weight: 400; color: var(--text-faint); }
.wx__grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s3) var(--s4); margin: 0; }
.wx__grid dt { font-family: var(--font-mono); font-size: 11px; letter-spacing: 0.1em; color: var(--text-faint); }
.wx__grid dd { margin: 2px 0 0; font-size: 15px; }
.wx__note { margin-top: var(--s4); font-size: 12px; color: var(--text-faint); }
</style>
