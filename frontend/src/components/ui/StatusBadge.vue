<script setup>
import { computed } from 'vue'

// status → 용어(CLAUDE.md §7). success=Raid Cleared, failed=Sunrise Breach
const props = defineProps({
  status: {
    type: String,
    default: 'idle',
    validator: (v) => ['success', 'caution', 'failed', 'info', 'idle'].includes(v),
  },
  label: { type: String, default: '' },
})

const DEFAULT_LABEL = {
  success: 'RAID CLEARED',
  caution: 'CAUTION',
  failed: 'SUNRISE BREACH',
  info: 'INTEL',
  idle: 'STANDBY',
}
const text = computed(() => props.label || DEFAULT_LABEL[props.status])

// 색만으로 구분하지 않도록 상태마다 아이콘 모양도 다르다
const ICON = {
  success: 'M5 12.5l4.5 4.5L19 7.5',
  caution: 'M12 4l9 16H3zM12 10v5M12 17.5v.5',
  failed: 'M6 6l12 12M18 6L6 18',
  info: 'M12 11v6M12 7v.5',
  idle: 'M8 12h8',
}
</script>

<template>
  <span class="badge" :class="`badge--${status}`" role="status">
    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path :d="ICON[status]" />
    </svg>
    <span class="badge__text">{{ text }}</span>
  </span>
</template>

<style scoped>
.badge {
  --tone: var(--text-dim);
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border: 1px solid color-mix(in srgb, var(--tone) 50%, transparent);
  border-radius: 999px;
  background: color-mix(in srgb, var(--tone) 14%, transparent);
  color: var(--tone);
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.08em;
  white-space: nowrap;
  /* 상태가 바뀔 때 색이 부드럽게 전환된다 */
  transition: color var(--dur) var(--ease), background-color var(--dur) var(--ease),
    border-color var(--dur) var(--ease);
}
.badge--success { --tone: var(--success); }
.badge--caution { --tone: var(--warning); }
.badge--failed { --tone: var(--danger); }
.badge--info { --tone: var(--cyan); }
</style>
