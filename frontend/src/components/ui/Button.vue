<script setup>
// loading 이면 클릭이 막히고 스피너가 보인다. type 기본값은 button (폼 오제출 방지).
defineProps({
  variant: { type: String, default: 'primary', validator: (v) => ['primary', 'ghost', 'danger'].includes(v) },
  type: { type: String, default: 'button' },
  loading: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
})
</script>

<template>
  <button class="btn" :class="`btn--${variant}`" :type="type" :disabled="disabled || loading" :aria-busy="loading">
    <span v-if="loading" class="btn__spin" aria-hidden="true" />
    <slot />
  </button>
</template>

<style scoped>
.btn {
  --tone: var(--cyan);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--s2);
  min-height: 40px;
  padding: 0 var(--s5);
  border: 1px solid color-mix(in srgb, var(--tone) 55%, transparent);
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--tone) 14%, transparent);
  color: var(--tone);
  font-family: var(--font-head);
  font-size: 14px;
  font-weight: 700;
  letter-spacing: 0.04em;
  cursor: pointer;
  transition: transform var(--dur-fast) var(--ease), box-shadow var(--dur) var(--ease),
    background-color var(--dur) var(--ease), border-color var(--dur) var(--ease);
}
.btn--ghost {
  --tone: var(--text-dim);
  border-color: var(--line);
  background: transparent;
}
.btn--danger { --tone: var(--danger); }

.btn:hover:not(:disabled) {
  background: color-mix(in srgb, var(--tone) 26%, transparent);
  border-color: var(--tone);
  box-shadow: 0 0 18px -4px color-mix(in srgb, var(--tone) 70%, transparent);
  transform: translateY(-1px);
}
.btn--ghost:hover:not(:disabled) { color: var(--text); }
.btn:active:not(:disabled) { transform: translateY(0) scale(0.98); }
.btn:disabled { opacity: 0.5; cursor: not-allowed; }

.btn__spin {
  width: 14px;
  height: 14px;
  border: 2px solid color-mix(in srgb, currentColor 30%, transparent);
  border-top-color: currentColor;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin { to { transform: rotate(360deg); } }
</style>
