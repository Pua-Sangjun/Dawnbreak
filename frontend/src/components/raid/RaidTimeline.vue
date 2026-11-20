<script setup>
import { computed } from 'vue'
import { episodeKey } from '../../composables/useRaidDraft'
import { formatTime, toMs } from '../../utils/time'
import Panel from '../ui/Panel.vue'
import Button from '../ui/Button.vue'

// 에피소드별 타임라인. 각 회차의 시작·종료와 종료 시각은 서버(judge.py)가 준 값이고,
// 여기서는 그 순간들을 막대의 위치로 옮겨 그리기만 한다 (판정 공식은 없다).
const props = defineProps({
  result: { type: Object, default: null },
  removable: { type: Boolean, default: false },
})
defineEmits(['remove'])

const tz = computed(() => props.result?.place.tz)
const rows = computed(() => {
  const r = props.result
  if (!r?.timeline.length) return []
  const t0 = toMs(r.start_at)
  const sunrise = toMs(r.sunrise_at)
  const span = Math.max(toMs(r.finish_at), sunrise) - t0
  const pct = (ms) => ((ms - t0) / span) * 100
  return r.timeline.map((t) => ({
    ...t,
    key: episodeKey(t),
    left: pct(toMs(t.start_at)),
    width: Math.max(pct(toMs(t.end_at)) - pct(toMs(t.start_at)), 1),
    late: toMs(t.end_at) > sunrise, // 이 회차가 일출 뒤에 끝나는지 (색 표시용)
    sunLeft: pct(sunrise),
  }))
})
</script>

<template>
  <Panel title="Raid Timeline" eyebrow="Episodes" tone="violet">
    <p v-if="!rows.length" class="tl__empty">시작 시각과 에피소드를 정하면 회차별 타임라인이 표시됩니다.</p>
    <template v-else>
      <p class="sr-only">에피소드 {{ rows.length }}편의 시작과 종료 시각 목록입니다. 일출은 {{ formatTime(result.sunrise_at, tz) }}입니다.</p>
      <ol class="tl">
        <li v-for="row in rows" :key="row.key" class="tl__row">
          <div class="tl__meta">
            <span class="mono tl__no">S{{ row.season }}E{{ row.number ?? '—' }}</span>
            <span class="tl__name">{{ row.name || '(제목 없음)' }}</span>
            <span class="mono tl__time">{{ formatTime(row.start_at, tz) }}–{{ formatTime(row.end_at, tz) }} · {{ row.runtime }}분</span>
            <Button v-if="removable" variant="ghost" class="tl__rm" :aria-label="`S${row.season}E${row.number} 제외`" @click="$emit('remove', row)">제외</Button>
          </div>
          <div class="tl__track" aria-hidden="true">
            <span class="tl__bar" :class="{ 'tl__bar--late': row.late }" :style="{ left: `${row.left}%`, width: `${row.width}%` }" />
            <span class="tl__sun" :style="{ left: `${row.sunLeft}%` }" />
          </div>
        </li>
      </ol>
      <p class="tl__legend"><span class="tl__dot tl__dot--ok" />일출 전 종료 <span class="tl__dot tl__dot--late" />일출 이후 종료 <span class="tl__dot tl__dot--sun" />일출 {{ formatTime(result.sunrise_at, tz) }}</p>
    </template>
  </Panel>
</template>

<style scoped>
.tl__empty { color: var(--text-dim); font-size: 14px; }
.tl { display: grid; gap: var(--s3); }
.tl__meta { display: flex; align-items: center; gap: var(--s3); flex-wrap: wrap; margin-bottom: 4px; }
.tl__no { color: var(--violet); font-size: 12px; }
.tl__name { flex: 1; min-width: 120px; font-size: 14px; }
.tl__time { color: var(--text-dim); font-size: 12px; }
.tl__rm { min-height: 30px; padding: 0 var(--s3); font-size: 12px; }
.tl__track { position: relative; height: 10px; border-radius: 999px; background: color-mix(in srgb, var(--panel) 80%, transparent); }
.tl__bar {
  position: absolute;
  top: 0;
  bottom: 0;
  border-radius: 999px;
  background: linear-gradient(90deg, var(--cyan), var(--violet));
  box-shadow: 0 0 10px -2px color-mix(in srgb, var(--cyan) 60%, transparent);
  transition: left var(--dur) var(--ease), width var(--dur) var(--ease);
}
.tl__bar--late { background: var(--danger); box-shadow: 0 0 10px -2px color-mix(in srgb, var(--danger) 60%, transparent); }
.tl__sun { position: absolute; top: -5px; bottom: -5px; width: 2px; background: var(--gold); box-shadow: 0 0 8px var(--gold); }
.tl__legend { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s2) var(--s4); margin-top: var(--s4); font-size: 12px; color: var(--text-dim); }
.tl__dot { display: inline-block; width: 10px; height: 10px; margin-right: 6px; border-radius: 50%; }
.tl__dot--ok { background: var(--cyan); }
.tl__dot--late { background: var(--danger); }
.tl__dot--sun { background: var(--gold); border-radius: 1px; width: 3px; }
</style>
