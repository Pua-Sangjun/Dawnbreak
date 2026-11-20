<script setup>
import { computed } from 'vue'
import { episodeKey } from '../../composables/useRaidDraft'
import Button from '../ui/Button.vue'
import { formatDuration } from '../../utils/time'

// 에피소드 목록. selectable 이면 체크박스로 고르고, 읽기 전용이면 러닝타임만 보여 준다.
// 러닝타임이 비어 있는 회차는 '미확인'으로 표시하고 고를 수 없다 (값을 만들지 않는다).
const props = defineProps({
  episodes: { type: Array, required: true },
  selected: { type: Object, default: () => ({}) },
  selectable: { type: Boolean, default: false },
})
defineEmits(['toggle', 'select-all', 'clear'])

const pickable = computed(() => props.episodes.filter((e) => e.runtime != null))
const allSelected = computed(() => pickable.value.length > 0 && pickable.value.every((e) => props.selected[episodeKey(e)]))
const unknownCount = computed(() => props.episodes.length - pickable.value.length)
</script>

<template>
  <div class="ep">
    <div v-if="selectable && pickable.length" class="ep__bar">
      <Button variant="ghost" @click="$emit(allSelected ? 'clear' : 'select-all')">
        {{ allSelected ? '시즌 선택 해제' : '시즌 전체 선택' }}
      </Button>
      <p v-if="unknownCount" class="ep__note">러닝타임을 알 수 없는 {{ unknownCount }}편은 고를 수 없습니다.</p>
    </div>

    <ul class="ep__list">
      <li v-for="e in episodes" :key="episodeKey(e)" class="ep__row" :class="{ 'ep__row--on': selected[episodeKey(e)] }">
        <label class="ep__label">
          <input
            v-if="selectable"
            type="checkbox"
            class="ep__check"
            :checked="!!selected[episodeKey(e)]"
            :disabled="e.runtime == null"
            @change="$emit('toggle', e)"
          />
          <span class="mono ep__no">E{{ e.number ?? '—' }}</span>
          <span class="ep__name">{{ e.name || '(제목 없음)' }}</span>
          <span v-if="e.runtime != null" class="mono ep__rt">{{ formatDuration(e.runtime) }}</span>
          <span v-else class="ep__unknown">러닝타임 미확인</span>
        </label>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.ep { display: flex; flex-direction: column; gap: var(--s3); }
.ep__bar { display: flex; align-items: center; gap: var(--s3); flex-wrap: wrap; }
.ep__note { font-size: 12px; color: var(--text-faint); }
.ep__list { display: grid; gap: 4px; max-height: 420px; overflow-y: auto; padding-right: 4px; }
.ep__row {
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  transition: background-color var(--dur) var(--ease), border-color var(--dur) var(--ease);
}
.ep__row:hover { background: color-mix(in srgb, var(--cyan) 6%, transparent); }
.ep__row--on { border-color: var(--line-strong); background: color-mix(in srgb, var(--cyan) 10%, transparent); }
.ep__label { display: flex; align-items: center; gap: var(--s3); min-height: 40px; padding: 4px var(--s3); cursor: pointer; }
.ep__check { width: 18px; height: 18px; accent-color: var(--cyan); flex-shrink: 0; }
.ep__check:disabled { cursor: not-allowed; }
.ep__no { width: 34px; color: var(--cyan); font-size: 13px; flex-shrink: 0; }
.ep__name { flex: 1; min-width: 0; font-size: 14px; }
.ep__rt { color: var(--text-dim); font-size: 13px; white-space: nowrap; }
.ep__unknown { color: var(--warning); font-size: 12px; white-space: nowrap; }
</style>
