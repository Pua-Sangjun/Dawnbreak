<script setup>
defineProps({
  title: { type: String, required: true },
  eyebrow: { type: String, default: '' },
  description: { type: String, default: '' },
})
</script>

<template>
  <header class="sec">
    <div>
      <p v-if="eyebrow" class="sec__eyebrow">{{ eyebrow }}</p>
      <h2 class="sec__title">{{ title }}</h2>
      <p v-if="description" class="sec__desc">{{ description }}</p>
    </div>
    <div v-if="$slots.actions" class="sec__actions"><slot name="actions" /></div>
  </header>
</template>

<style scoped>
.sec {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--s4);
  padding-bottom: var(--s3);
  border-bottom: 1px solid var(--line);
}
.sec__eyebrow {
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--cyan);
}
.sec__title {
  font-family: var(--font-head);
  font-size: 22px;
  font-weight: 700;
}
.sec__desc { margin-top: 2px; color: var(--text-dim); font-size: 14px; }
.sec__actions { display: flex; gap: var(--s2); flex-shrink: 0; }

@media (max-width: 767.98px) {
  .sec { flex-direction: column; align-items: flex-start; }
}
</style>
