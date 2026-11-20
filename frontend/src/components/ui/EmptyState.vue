<script setup>
import ArtImage from './ArtImage.vue'

// art: 에너지 코어 일러스트 표시 여부 (배경 처리는 ArtImage 가 담당).
defineProps({
  title: { type: String, required: true },
  description: { type: String, default: '' },
  art: { type: Boolean, default: false },
})
</script>

<template>
  <div class="empty">
    <ArtImage v-if="art" class="empty__art" src="/assets/objects/energy-core.png" />
    <svg v-else class="empty__icon" viewBox="0 0 48 48" width="44" height="44" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
      <circle cx="24" cy="24" r="18" stroke-dasharray="4 5" />
      <circle cx="24" cy="24" r="3" />
    </svg>
    <h3 class="empty__title">{{ title }}</h3>
    <p v-if="description" class="empty__desc">{{ description }}</p>
    <div v-if="$slots.default" class="empty__action"><slot /></div>
  </div>
</template>

<style scoped>
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--s2);
  padding: var(--s6) var(--s4);
  text-align: center;
}
.empty__icon { color: var(--text-faint); }
.empty__art { width: 180px; }
.empty__title { font-family: var(--font-head); font-size: 18px; font-weight: 700; }
.empty__desc { max-width: 42ch; color: var(--text-dim); font-size: 14px; word-break: keep-all; }
.empty__action { margin-top: var(--s3); }
</style>
