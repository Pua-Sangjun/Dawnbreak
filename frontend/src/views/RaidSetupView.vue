<script setup>
import { computed, onMounted, ref, toRef, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useLeaveProtection } from '../composables/useLeaveProtection'
import { useRaidDraft } from '../composables/useRaidDraft'
import { useRaidJudge } from '../composables/useRaidJudge'
import { createRaid, updateRaid } from '../services/raidStoreApi'
import { formatDuration } from '../utils/time'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import TextField from '../components/ui/TextField.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import ShowSearch from '../components/raid/ShowSearch.vue'
import SeasonTabs from '../components/raid/SeasonTabs.vue'
import EpisodePicker from '../components/raid/EpisodePicker.vue'
import PlacePicker from '../components/raid/PlacePicker.vue'
import VerdictCard from '../components/raid/VerdictCard.vue'
import WeatherPanel from '../components/raid/WeatherPanel.vue'

// Raid Setup: 작품·에피소드·시작 시각·도시를 정하면 오른쪽 판정이 자동으로 다시 계산된다. 저장·수정도 여기서 한다.
// 신규 모드와 수정 모드를 분명히 구분하고, 수정 모드에서는 덮어쓰기 전에 한 번 더 확인한다.
const route = useRoute()
const router = useRouter()
const {
  draft, catalog, catalogState: cat, selectedList, previewTotalMin, mode, dirty,
  changeShow, toggle, selectSeason, loadRaid, reset, detach, markSaved, confirmDiscard, payload,
} = useRaidDraft()
useLeaveProtection()

const judge = useRaidJudge(
  {
    episodes: selectedList,
    area: computed(() => draft.place?.name ?? ''),
    lat: computed(() => draft.place?.lat ?? null),
    lon: computed(() => draft.place?.lon ?? null),
    date: toRef(draft, 'date'),
    start: toRef(draft, 'start'),
  },
  { immediate: true },
)

const searching = ref(!cat.show)
const loadError = ref(null)
const saving = ref(false)
const saveError = ref(null)
const saved = ref(null)
const confirmingOverwrite = ref(false)

async function openRaid(id) {
  loadError.value = null
  saved.value = null
  confirmingOverwrite.value = false
  try {
    await loadRaid(id)
    searching.value = false
  } catch (e) {
    loadError.value = e
  }
}

onMounted(() => {
  const id = Number(route.query.raid)
  if (id && draft.raidId !== id) openRaid(id)
})
// 같은 화면에서 ?raid=ID 만 바뀌는 경우(뒤로 가기 등). 이탈 확인은 useLeaveProtection 이 이미 했다.
watch(
  () => route.query.raid,
  (value) => {
    const id = Number(value)
    if (id && id !== draft.raidId) openRaid(id)
  },
)

const episodes = computed(() => cat.episodesBySeason[cat.active] ?? [])
const selectedHere = computed(() => episodes.value.filter((e) => draft.selected[`${e.season}:${e.number ?? e.name}`]).length)

async function pickShow(show) {
  searching.value = false
  saved.value = null
  await changeShow(show)
}

// 저장할 수 없는 이유를 한 곳에서 계산해 버튼 옆에 보여 준다
const blockers = computed(() => {
  const out = []
  if (!selectedList.value.length) out.push('에피소드를 고르세요')
  if (!draft.place) out.push('도시를 고르세요')
  if (!draft.date) out.push('시작 날짜를 정하세요')
  if (!draft.start) out.push('시작 시각을 정하세요')
  if (!(draft.title.trim() || cat.show?.name)) out.push('제목을 입력하세요')
  return out
})

// asNew: 수정 중인 내용을 기존 Raid 는 그대로 두고 '새 Raid'로 저장한다
async function save({ asNew = false } = {}) {
  saving.value = true
  saveError.value = null
  confirmingOverwrite.value = false
  const previous = draft.raidId
  if (asNew) detach()
  try {
    const body = payload()
    const raid = draft.raidId ? await updateRaid(draft.raidId, body) : await createRaid(body)
    markSaved(raid) // 이후 저장은 이 Raid 를 수정한다 (중복 저장 방지)
    saved.value = raid
    // 주소를 지금 수정 중인 Raid 에 맞춘다. 안 그러면 새로고침 때 다른 Raid(이전 ?raid=)가 열려 엉뚱한 Raid 를 덮어쓸 수 있다.
    if (Number(route.query.raid) !== raid.id) router.replace({ path: route.path, query: { raid: raid.id } })
  } catch (e) {
    if (asNew) draft.raidId = previous // 실패하면 원래 수정 대상으로 돌아간다
    saveError.value = e
  } finally {
    saving.value = false
  }
}

function startOver() {
  if (!confirmDiscard()) return
  reset()
  saved.value = null
  searching.value = true
}

function cancelEdit() {
  if (!confirmDiscard()) return
  reset() // 먼저 초안을 버려서 이동할 때 이탈 확인이 한 번 더 뜨지 않게 한다
  router.push('/raids')
}
</script>

<template>
  <div class="setup">
    <SectionHeader
      eyebrow="Raid Setup"
      :title="mode === 'edit' ? `Raid #${draft.raidId} 수정` : '새 Raid 설정'"
      description="작품과 에피소드, 시작 시각, 도시를 정하면 일출 전 완료 가능 여부가 자동으로 계산됩니다."
    >
      <template #actions><Button variant="ghost" @click="startOver">처음부터</Button></template>
    </SectionHeader>

    <Panel v-if="mode === 'edit'" tone="violet" class="setup__banner" role="status">
      <div class="setup__bannerrow">
        <div class="setup__bannertext">
          <StatusBadge status="info" label="수정 모드" />
          <p><strong>Raid #{{ draft.raidId }}</strong> · {{ draft.title || '제목 없음' }} — 저장하면 이 Raid를 <strong>덮어씁니다</strong>.</p>
          <p v-if="dirty" class="setup__dirty">저장하지 않은 변경이 있습니다.</p>
        </div>
        <div class="setup__bannerbtns">
          <Button variant="ghost" @click="cancelEdit">수정 취소</Button>
          <Button variant="ghost" :loading="saving" :disabled="!!blockers.length" @click="save({ asNew: true })">새 Raid로 저장</Button>
        </div>
      </div>
    </Panel>
    <p v-else class="setup__mode"><StatusBadge status="idle" label="신규 모드" /> <span>저장하면 새 Raid가 만들어집니다.</span></p>

    <ErrorState v-if="loadError" title="Raid를 불러오지 못했습니다" :message="loadError.message" :retryable="false" />

    <div class="setup__grid">
      <div class="setup__col">
        <Panel title="1 · 작품" eyebrow="Intel Database">
          <div v-if="cat.show && !searching" class="setup__show">
            <img v-if="cat.show.image" class="setup__img" :src="cat.show.image" alt="" width="46" height="64" />
            <div class="setup__showtext">
              <strong>{{ cat.show.name }}</strong>
              <small>{{ cat.seasons.length }}개 시즌</small>
            </div>
            <Button variant="ghost" @click="searching = true">작품 변경</Button>
          </div>
          <div v-else>
            <p v-if="!cat.show && selectedList.length" class="setup__note">저장된 Raid의 에피소드가 선택되어 있습니다. 작품을 다시 찾으면 에피소드 목록을 볼 수 있습니다.</p>
            <ShowSearch @select="pickShow" />
          </div>
        </Panel>

        <Panel title="2 · 에피소드" eyebrow="Select" tone="violet">
          <LoadingIndicator v-if="cat.loading && !cat.seasons.length" label="시즌·에피소드 조회 중…" />
          <ErrorState v-else-if="cat.error" :message="cat.error.message" :retryable="false" />
          <p v-else-if="!cat.show" class="setup__note">작품을 고르면 에피소드가 여기에 나옵니다.</p>
          <div v-else class="setup__eps">
            <SeasonTabs :seasons="cat.seasons" :model-value="cat.active" @update:model-value="catalog.openSeason($event)" />
            <p v-if="cat.seasonError" class="setup__warn">{{ cat.seasonError.message }}</p>
            <EpisodePicker
              v-else
              selectable
              :episodes="episodes"
              :selected="draft.selected"
              @toggle="toggle"
              @select-all="selectSeason(cat.active, true)"
              @clear="selectSeason(cat.active, false)"
            />
          </div>
          <template #footer>
            선택 <strong>{{ selectedList.length }}</strong>편 (이 시즌 {{ selectedHere }}편) · 러닝타임 합계 <strong class="mono">{{ formatDuration(previewTotalMin) }}</strong>
            <small class="setup__preview">미리보기 · 판정은 서버가 계산합니다</small>
          </template>
        </Panel>

        <Panel title="3 · 시작 시각과 도시" eyebrow="Start" tone="gold">
          <div class="setup__when">
            <TextField v-model="draft.date" label="시작 날짜 (현지)" type="date" />
            <TextField v-model="draft.start" label="시작 시각 (현지)" type="time" />
          </div>
          <p class="setup__note">날짜와 시각은 아래에서 고른 도시의 현지 시각입니다. 마감은 시작 이후 첫 일출입니다.</p>
          <PlacePicker v-model="draft.place" />
        </Panel>
      </div>

      <div class="setup__col setup__col--sticky">
        <VerdictCard :result="judge.result.value" :loading="judge.loading.value" :error="judge.error.value" />

        <Panel title="저장" eyebrow="Raid" :tone="mode === 'edit' ? 'violet' : 'cyan'">
          <div class="setup__form">
            <TextField v-model="draft.title" label="Raid 제목" :placeholder="cat.show?.name || '예: 주말 정주행'" maxlength="200" />
            <ul v-if="blockers.length" class="setup__blockers"><li v-for="b in blockers" :key="b">{{ b }}</li></ul>

            <Button v-if="mode === 'new'" :loading="saving" :disabled="!!blockers.length" @click="save()">Raid 저장</Button>
            <template v-else>
              <Button v-if="!confirmingOverwrite" :disabled="!!blockers.length" @click="confirmingOverwrite = true">Raid 수정 저장</Button>
              <div v-else class="setup__confirm" role="alert">
                <p>Raid #{{ draft.raidId }}의 기존 내용이 바뀝니다. 덮어쓸까요?</p>
                <div class="setup__confirmbtns">
                  <Button variant="danger" :loading="saving" @click="save()">정말 덮어쓰기</Button>
                  <Button variant="ghost" :disabled="saving" @click="confirmingOverwrite = false">취소</Button>
                </div>
              </div>
            </template>
          </div>

          <p v-if="saveError" class="setup__err" role="alert">{{ saveError.message }}</p>
          <div v-if="saved" class="setup__saved" role="status">
            <StatusBadge status="success" label="저장됨" />
            <p>Raid #{{ saved.id }} · {{ saved.title }}</p>
            <div v-if="saved.overlaps.length" class="setup__overlap">
              <StatusBadge status="caution" label="시간 겹침" />
              <p>저장은 되었지만 다음 Raid와 시간이 겹칩니다:</p>
              <ul><li v-for="o in saved.overlaps" :key="o.id">#{{ o.id }} {{ o.title }}</li></ul>
            </div>
            <p class="setup__links">
              <RouterLink :to="{ path: '/analysis', query: { raid: saved.id } }">분석 보기</RouterLink> ·
              <RouterLink to="/raids">Raid 목록</RouterLink>
            </p>
          </div>
        </Panel>

        <WeatherPanel :place="draft.place" :date="draft.date" :start="draft.start" />
        <RouterLink v-if="selectedList.length && draft.place" class="setup__analysis" :to="draft.raidId ? { path: '/analysis', query: { raid: draft.raidId } } : '/analysis'">
          상세 분석 · 회차별 타임라인 보기 →
        </RouterLink>
      </div>
    </div>
  </div>
</template>

<style scoped>
.setup { display: flex; flex-direction: column; gap: var(--s4); max-width: 1280px; }
.setup__mode { display: flex; align-items: center; gap: var(--s3); font-size: 13px; color: var(--text-dim); }
.setup__bannerrow { display: flex; align-items: center; justify-content: space-between; gap: var(--s4); flex-wrap: wrap; }
.setup__bannertext { display: grid; justify-items: start; gap: var(--s2); font-size: 14px; }
.setup__bannerbtns { display: flex; gap: var(--s2); flex-wrap: wrap; }
.setup__dirty { color: var(--warning); font-size: 13px; }
.setup__confirm { display: grid; gap: var(--s3); padding: var(--s3); border: 1px solid color-mix(in srgb, var(--danger) 50%, transparent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--danger) 8%, transparent); font-size: 14px; }
.setup__confirmbtns { display: flex; gap: var(--s2); flex-wrap: wrap; }
.setup__grid { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: var(--s5); align-items: start; }
.setup__col { display: flex; flex-direction: column; gap: var(--s4); min-width: 0; }
.setup__col--sticky { position: sticky; top: var(--s4); }
.setup__show { display: flex; align-items: center; gap: var(--s3); }
.setup__img { width: 46px; height: 64px; object-fit: cover; border-radius: var(--radius-sm); }
.setup__showtext { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.setup__showtext strong { font-family: var(--font-head); font-size: 17px; }
.setup__showtext small { color: var(--text-dim); }
.setup__note { color: var(--text-dim); font-size: 13px; margin-bottom: var(--s3); }
.setup__warn { color: var(--warning); font-size: 14px; }
.setup__eps { display: flex; flex-direction: column; gap: var(--s4); }
.setup__preview { display: block; margin-top: 2px; color: var(--text-faint); }
.setup__when { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s4); margin-bottom: var(--s3); }
.setup__form { display: grid; gap: var(--s3); }
.setup__blockers { padding-left: var(--s4); list-style: disc; font-size: 13px; color: var(--warning); }
.setup__err { margin-top: var(--s3); color: var(--danger); font-size: 14px; }
.setup__saved { display: grid; gap: var(--s2); margin-top: var(--s4); padding-top: var(--s4); border-top: 1px solid var(--line); font-size: 14px; }
.setup__overlap { padding: var(--s3); border: 1px solid color-mix(in srgb, var(--warning) 40%, transparent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--warning) 8%, transparent); }
.setup__overlap ul { margin-top: 4px; padding-left: var(--s4); list-style: disc; }
.setup__links a, .setup__analysis { color: var(--cyan); }
.setup__links a:hover, .setup__analysis:hover { text-decoration: underline; }
.setup__analysis { font-family: var(--font-head); font-size: 14px; }
.setup .tf { margin-bottom: 0; }

@media (max-width: 1199.98px) {
  .setup__grid { grid-template-columns: minmax(0, 1fr); }
  .setup__col--sticky { position: static; }
}
@media (max-width: 767.98px) {
  .setup__when { grid-template-columns: minmax(0, 1fr); }
}
</style>
