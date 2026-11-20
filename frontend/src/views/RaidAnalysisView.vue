<script setup>
import { computed, onMounted, ref, toRef } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useLeaveProtection } from '../composables/useLeaveProtection'
import { useRaidDraft } from '../composables/useRaidDraft'
import { useRaidJudge } from '../composables/useRaidJudge'
import Panel from '../components/ui/Panel.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import Button from '../components/ui/Button.vue'
import VerdictCard from '../components/raid/VerdictCard.vue'
import RaidTimeline from '../components/raid/RaidTimeline.vue'
import WeatherPanel from '../components/raid/WeatherPanel.vue'

// Raid Analysis: 지금 만들고 있는(또는 저장된) Raid 의 상세 판정. 타임라인에서 에피소드를 빼면 자동으로 다시 계산한다.
const route = useRoute()
const { draft, selectedList, toggle, loadRaid, mode, dirty } = useRaidDraft()
useLeaveProtection() // 수정 중인 변경이 있으면 다른 화면으로 가기 전에 확인한다

const judge = useRaidJudge(
  {
    episodes: selectedList,
    area: computed(() => draft.place?.name ?? ''),
    lat: computed(() => draft.place?.lat ?? null),
    lon: computed(() => draft.place?.lon ?? null),
    date: toRef(draft, 'date'),
    start: toRef(draft, 'start'),
  },
  { delay: 200 },
)

const loading = ref(false)
const loadError = ref(null)

onMounted(async () => {
  const id = Number(route.query.raid)
  if (id && draft.raidId !== id) {
    loading.value = true
    try {
      await loadRaid(id)
    } catch (e) {
      loadError.value = e
    } finally {
      loading.value = false
    }
  }
  judge.refresh()
})

const ready = computed(() => selectedList.value.length > 0 && draft.place)
const tz = computed(() => judge.result.value?.place.tz)
</script>

<template>
  <div class="ana">
    <SectionHeader eyebrow="Raid Analysis" :title="draft.title || '레이드 분석'" description="일출 전에 끝낼 수 있는지, 회차별로 언제 끝나는지 확인합니다.">
      <template #actions>
        <RouterLink :to="draft.raidId ? { path: '/setup', query: { raid: draft.raidId } } : '/setup'"><Button variant="ghost">Raid Setup에서 수정</Button></RouterLink>
      </template>
    </SectionHeader>

    <LoadingIndicator v-if="loading" label="Raid 불러오는 중…" />
    <ErrorState v-else-if="loadError" title="Raid를 불러오지 못했습니다" :message="loadError.message" :retryable="false" />
    <Panel v-else-if="!ready">
      <EmptyState title="분석할 Raid가 없습니다" description="Raid Setup에서 작품과 에피소드, 도시를 정하거나 Raids에서 저장된 Raid를 선택하세요.">
        <RouterLink to="/setup"><Button>Raid Setup으로</Button></RouterLink>
      </EmptyState>
    </Panel>

    <div v-else class="ana__grid">
      <div class="ana__col">
        <VerdictCard :result="judge.result.value" :loading="judge.loading.value" :error="judge.error.value" />
        <p v-if="mode === 'edit' && dirty" class="ana__dirty" role="status">Raid #{{ draft.raidId }}의 저장된 내용과 다릅니다. 변경을 남기려면 Raid Setup에서 저장하세요.</p>
      </div>
      <div class="ana__col">
        <RaidTimeline :result="judge.result.value" removable @remove="toggle" />
        <WeatherPanel :place="draft.place" :date="draft.date" :start="draft.start" />
      </div>
    </div>
    <p v-if="tz" class="ana__tz mono">모든 시각은 {{ draft.place?.name }}의 현지 시각입니다 ({{ tz }}).</p>
  </div>
</template>

<style scoped>
.ana { display: flex; flex-direction: column; gap: var(--s4); max-width: 1280px; }
.ana__grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: var(--s5); align-items: start; }
.ana__col { display: flex; flex-direction: column; gap: var(--s4); min-width: 0; }
.ana__dirty { padding: var(--s3); border: 1px solid color-mix(in srgb, var(--warning) 40%, transparent); border-radius: var(--radius-sm); font-size: 13px; color: var(--text-dim); }
.ana__tz { font-size: 12px; color: var(--text-faint); }

@media (max-width: 1199.98px) {
  .ana__grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
