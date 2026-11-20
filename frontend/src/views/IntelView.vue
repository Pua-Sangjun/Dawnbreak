<script setup>
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useRaidDraft } from '../composables/useRaidDraft'
import { useShowCatalog } from '../composables/useShowCatalog'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ShowSearch from '../components/raid/ShowSearch.vue'
import SeasonTabs from '../components/raid/SeasonTabs.vue'
import EpisodePicker from '../components/raid/EpisodePicker.vue'

// Intel Database: 작품을 찾아 시즌·에피소드·러닝타임을 확인하고, Raid Setup 으로 넘긴다.
// 이 화면의 조회 상태는 화면 안에서만 쓴다 (만들고 있는 Raid 초안을 건드리지 않는다).
const router = useRouter()
const catalog = useShowCatalog()
const state = catalog.state
const { startWithShow } = useRaidDraft()

const episodes = computed(() => state.episodesBySeason[state.active] ?? [])
const meta = computed(() => {
  const s = state.show
  if (!s) return ''
  return [s.premiered?.slice(0, 4), s.status, s.genres?.join(' · ')].filter(Boolean).join(' · ')
})

function createRaid() {
  startWithShow({ id: state.show.id, name: state.show.name, image: state.show.image }, state.active) // 기다리지 않고 바로 이동 — Setup 이 로딩을 보여 준다
  router.push('/setup')
}
</script>

<template>
  <div class="intel">
    <SectionHeader eyebrow="Intel Database" title="작품 검색" description="TVMaze에서 작품과 에피소드 러닝타임을 확인합니다." />
    <Panel><ShowSearch @select="catalog.openShow($event)" /></Panel>

    <template v-if="state.show">
      <SectionHeader eyebrow="Intel" title="작품 상세" />
      <Panel :title="state.show.name" :eyebrow="meta || 'Show'" tone="violet">
        <LoadingIndicator v-if="state.loading && !state.seasons.length" label="작품 정보 조회 중…" />
        <ErrorState v-else-if="state.error" :message="state.error.message" :retryable="false" />
        <div v-else class="intel__detail">
          <div class="intel__top">
            <img v-if="state.show.image" class="intel__img" :src="state.show.image" :alt="`${state.show.name} 포스터`" width="105" height="148" />
            <div class="intel__facts">
              <p v-if="state.show.averageRuntime" class="mono">평균 러닝타임 {{ state.show.averageRuntime }}분 <small>(표시용 · Raid 계산에는 에피소드별 값만 사용)</small></p>
              <p v-if="state.show.rating" class="mono">평점 {{ state.show.rating }}</p>
              <a v-if="state.show.url" class="intel__link" :href="state.show.url" target="_blank" rel="noopener noreferrer">TVmaze에서 보기 ↗</a>
              <Button class="intel__cta" :disabled="state.active == null" @click="createRaid">이 작품으로 Raid 만들기</Button>
            </div>
          </div>

          <EmptyState v-if="!state.seasons.length" title="시즌 정보가 없습니다" description="TVMaze에 시즌 정보가 등록되지 않은 작품입니다." />
          <template v-else>
            <SeasonTabs :seasons="state.seasons" :model-value="state.active" @update:model-value="catalog.openSeason($event)" />
            <p v-if="state.seasonError" class="intel__warn">{{ state.seasonError.message }}</p>
            <EpisodePicker v-else :episodes="episodes" />
          </template>
        </div>
      </Panel>
    </template>
  </div>
</template>

<style scoped>
.intel { display: flex; flex-direction: column; gap: var(--s4); max-width: 1100px; }
.intel > .sec { margin-top: var(--s3); }
.intel__detail { display: flex; flex-direction: column; gap: var(--s4); }
.intel__top { display: flex; gap: var(--s5); }
.intel__img { flex-shrink: 0; width: 105px; height: 148px; object-fit: cover; border: 1px solid var(--line); border-radius: var(--radius-sm); }
.intel__facts { display: flex; flex-direction: column; align-items: flex-start; gap: var(--s2); font-size: 14px; }
.intel__facts small { color: var(--text-faint); font-family: var(--font-ui); }
.intel__link { color: var(--cyan); font-size: 13px; }
.intel__link:hover { text-decoration: underline; }
.intel__cta { margin-top: var(--s2); }
.intel__warn { color: var(--warning); font-size: 14px; }

@media (max-width: 767.98px) {
  .intel__top { flex-direction: column; }
}
</style>
