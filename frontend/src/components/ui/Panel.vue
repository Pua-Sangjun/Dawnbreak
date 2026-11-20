<script setup>
// tone: 패널의 강조색. glow 는 hover 시 은은한 발광 (기본 켜짐).
defineProps({
  title: { type: String, default: '' },
  eyebrow: { type: String, default: '' },
  tone: { type: String, default: 'cyan', validator: (v) => ['cyan', 'violet', 'gold', 'success', 'danger'].includes(v) },
  glow: { type: Boolean, default: true },
})
</script>

<template>
  <section class="panel" :class="[`panel--${tone}`, { 'panel--glow': glow }]">
    <header v-if="title || $slots.actions" class="panel__head">
      <div>
        <p v-if="eyebrow" class="panel__eyebrow">{{ eyebrow }}</p>
        <h3 v-if="title" class="panel__title">{{ title }}</h3>
      </div>
      <div v-if="$slots.actions" class="panel__actions"><slot name="actions" /></div>
    </header>
    <div class="panel__body"><slot /></div>
    <footer v-if="$slots.footer" class="panel__foot"><slot name="footer" /></footer>
  </section>
</template>

<style scoped>
.panel {
  --tone: var(--cyan);
  position: relative;
  border: 1px solid color-mix(in srgb, var(--tone) 22%, transparent);
  border-radius: var(--radius);
  background: linear-gradient(
    180deg,
    color-mix(in srgb, var(--panel) 76%, transparent),
    color-mix(in srgb, var(--navy) 88%, transparent)
  );
  backdrop-filter: blur(8px);
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}
.panel--violet { --tone: var(--violet); }
.panel--gold { --tone: var(--gold); }
.panel--success { --tone: var(--success); }
.panel--danger { --tone: var(--danger); }

/* 모서리 표식 — 이미지가 아니라 CSS 로 그린다 */
.panel::before,
.panel::after {
  content: '';
  position: absolute;
  width: 12px;
  height: 12px;
  border: 2px solid var(--tone);
  pointer-events: none;
}
.panel::before { top: -1px; left: -1px; border-right: 0; border-bottom: 0; border-top-left-radius: var(--radius); }
.panel::after { right: -1px; bottom: -1px; border-left: 0; border-top: 0; border-bottom-right-radius: var(--radius); }

.panel--glow:hover {
  border-color: color-mix(in srgb, var(--tone) 55%, transparent);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--tone) 18%, transparent),
    0 0 28px -8px color-mix(in srgb, var(--tone) 55%, transparent);
}

.panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--s3);
  padding: var(--s4) var(--s5) 0;
}
.panel__eyebrow {
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--tone);
}
.panel__title {
  font-family: var(--font-head);
  font-size: 17px;
  font-weight: 700;
  letter-spacing: 0.01em;
}
.panel__body { padding: var(--s4) var(--s5) var(--s5); }
.panel__foot {
  padding: var(--s3) var(--s5);
  border-top: 1px solid color-mix(in srgb, var(--tone) 14%, transparent);
  color: var(--text-dim);
  font-size: 13px;
}

@media (max-width: 767.98px) {
  .panel__head { padding: var(--s4) var(--s4) 0; }
  .panel__body { padding: var(--s3) var(--s4) var(--s4); }
  .panel__foot { padding: var(--s3) var(--s4); }
}
</style>
