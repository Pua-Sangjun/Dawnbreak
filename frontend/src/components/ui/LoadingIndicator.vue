<script setup>
defineProps({ label: { type: String, default: '분석 중…' } })
</script>

<template>
  <div class="load" role="status" aria-live="polite">
    <span class="load__ring" aria-hidden="true"><span class="load__core" /></span>
    <span class="load__label mono">{{ label }}</span>
  </div>
</template>

<style scoped>
.load { display: inline-flex; align-items: center; gap: var(--s3); color: var(--cyan); }
.load__ring {
  position: relative;
  width: 36px;
  height: 36px;
  border: 2px solid color-mix(in srgb, var(--cyan) 22%, transparent);
  border-top-color: var(--cyan);
  border-right-color: var(--violet);
  border-radius: 50%;
  animation: spin 1.1s linear infinite;
}
.load__core {
  position: absolute;
  inset: 11px;
  border-radius: 50%;
  background: var(--cyan);
  box-shadow: 0 0 12px var(--cyan);
  animation: pulse 1.6s ease-in-out infinite;
}
.load__label { font-size: 13px; letter-spacing: 0.08em; }

@keyframes spin { to { transform: rotate(360deg); } }
@keyframes pulse { 50% { opacity: 0.35; } }
</style>
