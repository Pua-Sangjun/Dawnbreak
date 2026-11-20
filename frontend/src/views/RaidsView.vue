<script setup>
import { onMounted, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useRaidDraft } from '../composables/useRaidDraft'
import { useRaidList } from '../composables/useRaidList'
import { deleteRaid } from '../services/raidStoreApi'
import { formatDateTime, formatDuration } from '../utils/time'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'

// 저장된 Raid 관리 (F3015, F3016): 목록 조회, 수정(Raid Setup으로), 삭제, 시간 겹침 표시.
const router = useRouter()
const { reset } = useRaidDraft()
const { raids, loading, error, load } = useRaidList()

const confirmId = ref(null)
const deletingId = ref(null)
const actionError = ref(null)

onMounted(load)

const STATUS = { SUCCESS: 'success', CAUTION: 'caution', FAILED: 'failed' }
const at = (raid, iso) => formatDateTime(iso, raid.tz)

async function remove(id) {
  deletingId.value = id
  actionError.value = null
  try {
    await deleteRaid(id)
    confirmId.value = null
    await load() // 겹침 표시가 바뀔 수 있어 목록 전체를 다시 받는다
  } catch (e) {
    actionError.value = e
  } finally {
    deletingId.value = null
  }
}

function newRaid() {
  reset()
  router.push('/setup')
}
</script>

<template>
  <div class="raids">
    <SectionHeader eyebrow="Raids" title="저장된 Raid" description="저장한 Raid를 확인하고 수정하거나 삭제합니다.">
      <template #actions><Button @click="newRaid">새 Raid</Button></template>
    </SectionHeader>

    <p v-if="actionError" class="raids__err" role="alert">{{ actionError.message }}</p>
    <LoadingIndicator v-if="loading && !raids.length" label="Raid 목록 불러오는 중…" />
    <ErrorState v-else-if="error" :message="error.message" @retry="load" />
    <Panel v-else-if="!raids.length">
      <EmptyState art title="저장된 Raid가 없습니다" description="Raid Setup에서 첫 Raid를 만들어 보세요.">
        <Button @click="newRaid">첫 Raid 만들기</Button>
      </EmptyState>
    </Panel>

    <ul v-else class="raids__list">
      <li v-for="raid in raids" :key="raid.id">
        <Panel :tone="raid.analysis.verdict === 'FAILED' ? 'danger' : raid.analysis.verdict === 'CAUTION' ? 'gold' : 'success'">
          <div class="raid">
            <div class="raid__main">
              <div class="raid__head">
                <h3 class="raid__title">{{ raid.title }}</h3>
                <StatusBadge :status="STATUS[raid.analysis.verdict] ?? 'idle'" />
                <StatusBadge v-if="raid.overlap_ids.length" status="caution" :label="`겹침 ${raid.overlap_ids.length}건`" />
              </div>
              <p class="raid__meta mono">
                #{{ raid.id }} · {{ raid.area }} · {{ at(raid, raid.analysis.start_at) }} → {{ at(raid, raid.analysis.finish_at) }}
              </p>
              <p class="raid__meta">
                일출 <span class="mono raid__sun">{{ at(raid, raid.analysis.sunrise_at) }}</span> ·
                {{ raid.analysis.episode_count }}편 · {{ formatDuration(raid.analysis.total_runtime_min) }} ·
                여유 <span class="mono">{{ raid.analysis.buffer_min >= 0 ? formatDuration(raid.analysis.buffer_min) : `−${formatDuration(raid.analysis.buffer_min)}` }}</span>
              </p>
              <p v-if="raid.overlap_ids.length" class="raid__overlap">
                다음 Raid와 시간이 겹칩니다: {{ raid.overlap_ids.map((id) => `#${id}`).join(', ') }}
              </p>
            </div>

            <div class="raid__actions">
              <RouterLink :to="{ path: '/analysis', query: { raid: raid.id } }"><Button variant="ghost">분석</Button></RouterLink>
              <RouterLink :to="{ path: '/setup', query: { raid: raid.id } }"><Button variant="ghost">수정</Button></RouterLink>
              <template v-if="confirmId === raid.id">
                <Button variant="danger" :loading="deletingId === raid.id" @click="remove(raid.id)">정말 삭제</Button>
                <Button variant="ghost" :disabled="deletingId === raid.id" @click="confirmId = null">취소</Button>
              </template>
              <Button v-else variant="danger" :aria-label="`Raid ${raid.id} 삭제`" @click="confirmId = raid.id">삭제</Button>
            </div>
          </div>
        </Panel>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.raids { display: flex; flex-direction: column; gap: var(--s4); max-width: 1100px; }
.raids__list { display: grid; gap: var(--s4); }
.raids__err { color: var(--danger); font-size: 14px; }
.raid { display: flex; justify-content: space-between; gap: var(--s5); }
.raid__main { min-width: 0; display: grid; gap: 4px; }
.raid__head { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s3); }
.raid__title { font-family: var(--font-head); font-size: 18px; font-weight: 700; }
.raid__meta { font-size: 13px; color: var(--text-dim); }
.raid__sun { color: var(--gold); }
.raid__overlap { font-size: 13px; color: var(--warning); }
.raid__actions { display: flex; align-items: flex-start; flex-wrap: wrap; justify-content: flex-end; gap: var(--s2); flex-shrink: 0; }

@media (max-width: 767.98px) {
  .raid { flex-direction: column; }
  .raid__actions { justify-content: flex-start; }
}
</style>
