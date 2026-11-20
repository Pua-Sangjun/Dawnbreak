<script setup>
import Button from './Button.vue'

// message 에는 사용자에게 보여도 되는 문장만 넣는다 (키·스택트레이스 등 상세 금지 — NF3002).
defineProps({
  title: { type: String, default: '요청을 처리하지 못했습니다' },
  message: { type: String, default: '잠시 후 다시 시도해 주세요.' },
  retryable: { type: Boolean, default: true },
})
defineEmits(['retry'])
</script>

<template>
  <div class="err" role="alert">
    <svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M12 3l10 18H2zM12 10v5M12 17.5v.5" />
    </svg>
    <h3 class="err__title">{{ title }}</h3>
    <p class="err__msg">{{ message }}</p>
    <Button v-if="retryable" variant="danger" @click="$emit('retry')">다시 시도</Button>
  </div>
</template>

<style scoped>
.err {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--s2);
  padding: var(--s6) var(--s4);
  text-align: center;
  color: var(--danger);
}
.err__title { font-family: var(--font-head); font-size: 18px; font-weight: 700; color: var(--text); }
.err__msg { max-width: 42ch; color: var(--text-dim); font-size: 14px; margin-bottom: var(--s2); word-break: keep-all; }
</style>
