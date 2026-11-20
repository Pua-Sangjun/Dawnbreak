<script setup>
import { useRoute } from 'vue-router'

const route = useRoute()
</script>

<template>
  <header class="head">
    <div class="head__title">
      <p class="head__eyebrow mono">DAWN BREAK · ONE NIGHT. ONE RAID. BEFORE DAWN.</p>
      <h1>
        {{ route.meta.title }}
        <span class="head__sub">{{ route.meta.sub }}</span>
      </h1>
    </div>
    <p class="head__user mono"><span class="head__dot" aria-hidden="true" />COMMANDER</p>
  </header>
</template>

<style scoped>
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s4);
  min-height: var(--header-h);
  padding: var(--s3) var(--s6);
  border-bottom: 1px solid var(--line);
  background: color-mix(in srgb, var(--void) 70%, transparent);
  backdrop-filter: blur(10px);
}
.head__eyebrow { font-size: 10px; letter-spacing: 0.18em; color: var(--text-faint); }
h1 { font-family: var(--font-head); font-size: 22px; font-weight: 700; line-height: 1.25; }
.head__sub { margin-left: var(--s2); font-family: var(--font-ui); font-size: 14px; font-weight: 400; color: var(--text-dim); }
.head__user {
  display: inline-flex;
  align-items: center;
  gap: var(--s2);
  padding: 6px 12px;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 12px;
  letter-spacing: 0.12em;
  color: var(--cyan);
  flex-shrink: 0;
}
.head__dot { width: 7px; height: 7px; border-radius: 50%; background: var(--cyan); box-shadow: 0 0 8px var(--cyan); }

@media (max-width: 767.98px) {
  .head { padding: var(--s3) var(--s4); }
  .head__eyebrow { display: none; }
  h1 { font-size: 18px; }
  .head__sub { display: block; margin: 0; font-size: 12px; }
}
</style>
