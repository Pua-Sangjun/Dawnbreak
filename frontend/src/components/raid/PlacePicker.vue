<script setup>
import { onUnmounted, ref } from 'vue'
import { searchPlaces } from '../../services/raidApi'
import Button from '../ui/Button.vue'
import TextField from '../ui/TextField.vue'
import LoadingIndicator from '../ui/LoadingIndicator.vue'
import ErrorState from '../ui/ErrorState.vue'
import SourceCredit from '../ui/SourceCredit.vue'

// 도시를 검색해 후보 중에서 고른다. 고르면 좌표를 함께 올리고, 이후 서버는 도시를 다시 찾지 않는다.
// v-model 값: { name, lat, lon } 또는 null
defineProps({ modelValue: { type: Object, default: null } })
const emit = defineEmits(['update:modelValue'])

const query = ref('')
const places = ref([])
const loading = ref(false)
const error = ref(null)
const searched = ref(false)

let controller = null
let seq = 0

async function submit() {
  const q = query.value.trim()
  if (!q) return
  controller?.abort()
  controller = new AbortController()
  const mine = ++seq
  loading.value = true
  error.value = null
  try {
    const data = await searchPlaces(q, controller.signal)
    if (mine !== seq) return
    places.value = data.places
  } catch (e) {
    if (e.name === 'AbortError' || mine !== seq) return
    places.value = []
    if (e.code !== 'NO_RESULT') error.value = e
  } finally {
    if (mine === seq) {
      loading.value = false
      searched.value = true
    }
  }
}

function choose(p) {
  emit('update:modelValue', { name: p.name, lat: p.lat, lon: p.lon })
  places.value = []
  searched.value = false
  query.value = ''
}

onUnmounted(() => controller?.abort())

const where = (p) => [p.region, p.country].filter(Boolean).join(', ')
</script>

<template>
  <div class="pp">
    <p class="pp__current" aria-live="polite">
      <span class="pp__label">선택한 도시</span>
      <strong v-if="modelValue">{{ modelValue.name }}</strong>
      <span v-else class="pp__none">아직 고르지 않았습니다</span>
      <small v-if="modelValue" class="mono">{{ modelValue.lat.toFixed(2) }}, {{ modelValue.lon.toFixed(2) }}</small>
    </p>

    <form class="pp__form" role="search" @submit.prevent="submit">
      <TextField v-model="query" class="pp__field" label="도시 검색" type="search" placeholder="예: Seoul, Tokyo" autocomplete="off" />
      <Button type="submit" variant="ghost" :loading="loading" :disabled="!query.trim()">검색</Button>
    </form>

    <div aria-live="polite">
      <LoadingIndicator v-if="loading" label="도시 찾는 중…" />
      <ErrorState v-else-if="error" :message="error.message" @retry="submit" />
      <p v-else-if="searched && !places.length" class="pp__none">그 도시를 찾지 못했습니다.</p>
      <ul v-else-if="places.length" class="pp__list">
        <li v-for="p in places" :key="`${p.lat},${p.lon}`">
          <button type="button" class="pp__item" @click="choose(p)">
            <strong>{{ p.name }}</strong>
            <small>{{ where(p) || '—' }}</small>
          </button>
        </li>
      </ul>
    </div>
    <SourceCredit source="place" />
  </div>
</template>

<style scoped>
.pp { display: flex; flex-direction: column; gap: var(--s3); }
.pp__current { display: flex; align-items: baseline; flex-wrap: wrap; gap: var(--s2); }
.pp__label { font-family: var(--font-mono); font-size: 11px; letter-spacing: 0.12em; color: var(--text-dim); text-transform: uppercase; }
.pp__current strong { font-family: var(--font-head); font-size: 17px; color: var(--cyan); }
.pp__current small { color: var(--text-faint); font-size: 12px; }
.pp__none { color: var(--text-faint); font-size: 13px; }
.pp__form { display: flex; align-items: flex-end; gap: var(--s3); }
.pp__field { flex: 1; }
.pp__list { display: flex; flex-wrap: wrap; gap: var(--s2); }
.pp__item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  min-height: 44px;
  padding: 6px var(--s3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: border-color var(--dur) var(--ease), background-color var(--dur) var(--ease);
}
.pp__item:hover { border-color: var(--cyan); background: color-mix(in srgb, var(--cyan) 8%, transparent); }
.pp__item small { color: var(--text-faint); font-size: 12px; }
</style>
