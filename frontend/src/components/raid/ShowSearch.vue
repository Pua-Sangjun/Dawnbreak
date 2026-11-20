<script setup>
import { onUnmounted, ref } from 'vue'
import { searchShows } from '../../services/intelApi'
import Button from '../ui/Button.vue'
import TextField from '../ui/TextField.vue'
import LoadingIndicator from '../ui/LoadingIndicator.vue'
import EmptyState from '../ui/EmptyState.vue'
import ErrorState from '../ui/ErrorState.vue'

// TVMaze 작품 검색(Intel Database). 고르면 select 이벤트로 작품 요약을 올린다.
const emit = defineEmits(['select'])

const query = ref('')
const shows = ref([])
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
    const data = await searchShows(q, controller.signal)
    if (mine !== seq) return
    shows.value = data.shows
  } catch (e) {
    if (e.name === 'AbortError' || mine !== seq) return
    shows.value = []
    if (e.code !== 'NO_RESULT') error.value = e // 결과 없음은 오류가 아니라 빈 상태다
  } finally {
    if (mine === seq) {
      loading.value = false
      searched.value = true
    }
  }
}

onUnmounted(() => controller?.abort())

const meta = (s) => [s.premiered?.slice(0, 4), s.genres.slice(0, 2).join(' · ')].filter(Boolean).join(' · ')
</script>

<template>
  <div class="ss">
    <form class="ss__form" role="search" @submit.prevent="submit">
      <TextField v-model="query" class="ss__field" label="작품 검색" type="search" placeholder="예: Stranger Things" autocomplete="off" />
      <Button type="submit" :loading="loading" :disabled="!query.trim()">검색</Button>
    </form>

    <div class="ss__body" aria-live="polite">
      <LoadingIndicator v-if="loading" label="Intel Database 조회 중…" />
      <ErrorState v-else-if="error" :message="error.message" @retry="submit" />
      <EmptyState v-else-if="searched && !shows.length" title="검색 결과가 없습니다" description="다른 제목이나 영문 제목으로 검색해 보세요." />
      <ul v-else-if="shows.length" class="ss__list">
        <li v-for="s in shows" :key="s.show_id">
          <button type="button" class="ss__item" @click="emit('select', s)">
            <img v-if="s.image" class="ss__img" :src="s.image" alt="" width="46" height="64" loading="lazy" />
            <span v-else class="ss__img ss__img--none" aria-hidden="true">NO IMG</span>
            <span class="ss__text">
              <strong>{{ s.title }}</strong>
              <small>{{ meta(s) || '정보 없음' }}</small>
              <small v-if="s.average_runtime" class="mono">평균 {{ s.average_runtime }}분 (표시용)</small>
            </span>
          </button>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.ss { display: flex; flex-direction: column; gap: var(--s4); }
.ss__form { display: flex; align-items: flex-end; gap: var(--s3); }
.ss__field { flex: 1; }
.ss__body { min-height: 24px; }
.ss__list { display: grid; gap: var(--s2); grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.ss__item {
  display: flex;
  gap: var(--s3);
  width: 100%;
  padding: var(--s2);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--navy) 80%, transparent);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease), transform var(--dur-fast) var(--ease);
}
.ss__item:hover { border-color: var(--cyan); box-shadow: 0 0 20px -8px var(--cyan); }
.ss__item:active { transform: scale(0.99); }
.ss__img { flex-shrink: 0; width: 46px; height: 64px; object-fit: cover; border-radius: var(--radius-sm); background: var(--panel); }
.ss__img--none { display: grid; place-items: center; font-family: var(--font-mono); font-size: 9px; color: var(--text-faint); }
.ss__text { display: flex; flex-direction: column; min-width: 0; line-height: 1.35; }
.ss__text strong { font-family: var(--font-head); font-size: 15px; }
.ss__text small { color: var(--text-dim); font-size: 12px; }

@media (max-width: 767.98px) {
  .ss__list { grid-template-columns: minmax(0, 1fr); }
}
</style>
