<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'

// target 은 날짜·시간대가 포함된 시각(Date, ISO 문자열, epoch ms)이다. "05:30" 같은 문자열은 받지 않는다.
const props = defineProps({
  target: { type: [Date, String, Number], required: true },
  label: { type: String, default: 'SUNRISE T-MINUS' },
})
const emit = defineEmits(['expired'])

const now = ref(Date.now())
let timer = null
let notified = false

const targetMs = computed(() => new Date(props.target).getTime())
const valid = computed(() => Number.isFinite(targetMs.value))
const remainingSec = computed(() => Math.max(0, Math.floor((targetMs.value - now.value) / 1000)))
const expired = computed(() => valid.value && targetMs.value <= now.value)

const pad = (n) => String(n).padStart(2, '0')
const display = computed(() => {
  if (!valid.value) return '--:--:--'
  const s = remainingSec.value
  return `${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`
})

function tick() {
  now.value = Date.now()
  if (expired.value && !notified) {
    notified = true
    emit('expired')
  }
}

onMounted(() => {
  tick()
  timer = setInterval(tick, 1000)
})
onUnmounted(() => clearInterval(timer))
</script>

<template>
  <div class="cd" :class="{ 'cd--expired': expired }" role="timer">
    <p class="cd__label">{{ label }}</p>
    <p class="cd__time mono">{{ display }}</p>
  </div>
</template>

<style scoped>
.cd { display: inline-block; }
.cd__label {
  font-family: var(--font-mono);
  font-size: 11px;
  letter-spacing: 0.16em;
  color: var(--text-faint);
}
.cd__time {
  font-size: clamp(32px, 6vw, 48px);
  font-weight: 600;
  line-height: 1.1;
  color: var(--gold);
  text-shadow: 0 0 18px color-mix(in srgb, var(--gold) 45%, transparent);
  transition: color var(--dur) var(--ease);
}
.cd--expired .cd__time {
  color: var(--danger);
  text-shadow: 0 0 18px color-mix(in srgb, var(--danger) 45%, transparent);
}
</style>
