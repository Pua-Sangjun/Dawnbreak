<script setup>
// 시즌 선택. 현재 시즌은 aria-pressed 로 알린다. 에피소드 수는 TVMaze 가 준 값이며 없으면 표시하지 않는다.
defineProps({
  seasons: { type: Array, required: true },
  modelValue: { type: Number, default: null },
})
defineEmits(['update:modelValue'])
</script>

<template>
  <div class="st" role="group" aria-label="시즌 선택">
    <button
      v-for="s in seasons"
      :key="s.season"
      type="button"
      class="st__btn"
      :aria-pressed="s.season === modelValue"
      @click="$emit('update:modelValue', s.season)"
    >
      <span class="mono">S{{ s.season }}</span>
      <small v-if="s.episode_count">{{ s.episode_count }}화</small>
    </button>
  </div>
</template>

<style scoped>
.st { display: flex; flex-wrap: wrap; gap: var(--s2); }
.st__btn {
  display: inline-flex;
  align-items: baseline;
  gap: 6px;
  min-height: 36px;
  padding: 0 var(--s3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-dim);
  cursor: pointer;
  transition: color var(--dur-fast) var(--ease), border-color var(--dur) var(--ease), background-color var(--dur) var(--ease);
}
.st__btn small { font-size: 11px; color: var(--text-faint); }
.st__btn:hover { color: var(--text); border-color: var(--line-strong); }
.st__btn[aria-pressed='true'] {
  color: var(--cyan);
  border-color: var(--cyan);
  background: color-mix(in srgb, var(--cyan) 12%, transparent);
}
</style>
