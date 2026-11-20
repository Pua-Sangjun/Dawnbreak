<script setup>
import { computed } from 'vue'

// 시간대별 요청 막대. 서버가 집계해 준 값(requests, failures)을 그리기만 한다 — 실패 비율 등을 다시 계산하지 않는다.
// 막대의 빨간 부분이 실패한 요청이다.
const props = defineProps({
  series: { type: Array, required: true }, // [{ hour_start, requests, failures }]
  label: { type: String, required: true }, // 스크린리더용 설명
  height: { type: Number, default: 48 },
})

const max = computed(() => Math.max(1, ...props.series.map((s) => s.requests)))
const bars = computed(() =>
  props.series.map((s) => ({
    key: s.hour_start,
    total: (s.requests / max.value) * 100,
    failed: s.requests ? (s.failures / s.requests) * 100 : 0, // 막대 안에서 실패가 차지하는 높이(%)
    title: `${new Date(s.hour_start).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', hourCycle: 'h23' })} · ${s.requests}건${s.failures ? ` (실패 ${s.failures})` : ''}`,
  })),
)
const empty = computed(() => props.series.every((s) => s.requests === 0))
</script>

<template>
  <div class="rb" role="img" :aria-label="label" :style="{ height: `${height}px` }">
    <span v-if="empty" class="rb__empty">이 기간의 호출 기록 없음</span>
    <span v-for="b in bars" :key="b.key" class="rb__slot" :title="b.title">
      <span v-if="b.total" class="rb__bar" :style="{ height: `${Math.max(b.total, 6)}%` }">
        <span v-if="b.failed" class="rb__fail" :style="{ height: `${b.failed}%` }" />
      </span>
    </span>
  </div>
</template>

<style scoped>
.rb { position: relative; display: flex; align-items: flex-end; gap: 2px; }
.rb__slot { flex: 1; min-width: 1px; height: 100%; display: flex; align-items: flex-end; }
.rb__bar { position: relative; display: flex; flex-direction: column; justify-content: flex-end; width: 100%; border-radius: 1px 1px 0 0; background: color-mix(in srgb, var(--cyan) 70%, transparent); transition: height var(--dur) var(--ease); }
.rb__fail { width: 100%; background: var(--danger); }
.rb__empty { position: absolute; inset: 0; display: grid; place-items: center; font-size: 12px; color: var(--text-faint); }
</style>
