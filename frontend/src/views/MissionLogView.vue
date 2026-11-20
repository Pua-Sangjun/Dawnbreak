<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { deleteSession, getSession, listSessions } from '../services/logApi'
import { getSessionId } from '../services/session'
import { formatLogTime } from '../utils/time'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'

// Mission Log: 세션별 실행 기록. 조회와 삭제만 있고 수정은 없다 (F3014).
// raid.* 는 'RAID'(Raid 저장·수정·삭제), agent.*·llm.* 는 'AGENT'(Commander Console 실행), 나머지는 'SYSTEM'(외부 API·Tool 호출)로 구분한다.
const sessions = ref([])
const listLoading = ref(true)
const listError = ref(null)
const selected = ref(null)
const events = ref([])
const detailLoading = ref(false)
const detailError = ref(null)
const filter = ref('ALL')
const confirmDelete = ref(false)
const currentSession = ref(null) // 서버가 발급한 이 탭의 세션 id (첫 요청 뒤에 알 수 있다)
const deleting = ref(false)

let listSeq = 0
let detailSeq = 0
let detailController = null

async function loadList() {
  const mine = ++listSeq
  listLoading.value = true
  try {
    const data = await listSessions()
    if (mine !== listSeq) return
    sessions.value = data
    currentSession.value = getSessionId()
    listError.value = null
  } catch (e) {
    if (mine === listSeq) listError.value = e
  } finally {
    if (mine === listSeq) listLoading.value = false
  }
}

async function open(id) {
  detailController?.abort()
  detailController = new AbortController()
  const mine = ++detailSeq
  selected.value = id
  filter.value = 'ALL'
  confirmDelete.value = false
  detailLoading.value = true
  detailError.value = null
  try {
    const data = await getSession(id, detailController.signal)
    if (mine !== detailSeq) return
    events.value = data.events
  } catch (e) {
    if (e.name === 'AbortError' || mine !== detailSeq) return
    events.value = []
    detailError.value = e
  } finally {
    if (mine === detailSeq) detailLoading.value = false
  }
}

async function remove() {
  deleting.value = true
  try {
    await deleteSession(selected.value)
    selected.value = null
    events.value = []
    confirmDelete.value = false
    await loadList()
  } catch (e) {
    detailError.value = e
  } finally {
    deleting.value = false
  }
}

onMounted(loadList)
onUnmounted(() => detailController?.abort())

const category = (e) => (e.event.startsWith('raid.') ? 'RAID' : e.event.startsWith('agent.') || e.event.startsWith('llm.') ? 'AGENT' : 'SYSTEM')
const counts = computed(() => ({
  ALL: events.value.length,
  RAID: events.value.filter((e) => category(e) === 'RAID').length,
  AGENT: events.value.filter((e) => category(e) === 'AGENT').length,
  SYSTEM: events.value.filter((e) => category(e) === 'SYSTEM').length,
}))
const shown = computed(() => (filter.value === 'ALL' ? events.value : events.value.filter((e) => category(e) === filter.value)))
const LEVEL = { INFO: 'info', WARN: 'caution', ERROR: 'failed' }
</script>

<template>
  <div class="log">
    <SectionHeader eyebrow="Mission Log" title="미션 로그" description="이 앱이 한 일의 기록입니다. 기록은 수정할 수 없고 삭제만 할 수 있습니다.">
      <template #actions><Button variant="ghost" :loading="listLoading" @click="loadList">새로고침</Button></template>
    </SectionHeader>

    <div class="log__grid">
      <Panel title="Sessions" eyebrow="세션 목록">
        <LoadingIndicator v-if="listLoading && !sessions.length" label="기록 불러오는 중…" />
        <ErrorState v-else-if="listError" :message="listError.message" @retry="loadList" />
        <EmptyState v-else-if="!sessions.length" title="기록이 없습니다" description="작품을 검색하거나 Raid를 분석하면 기록이 쌓입니다." />
        <ul v-else class="log__sessions">
          <li v-for="s in sessions" :key="s.session_id">
            <button type="button" class="log__session" :aria-pressed="selected === s.session_id" @click="open(s.session_id)">
              <span class="mono log__id">{{ s.session_id }}</span>
              <span v-if="s.session_id === currentSession" class="log__now mono">현재 세션</span>
              <span class="log__when">{{ formatLogTime(s.started_at) }}</span>
              <span class="log__counts mono">
                {{ s.events }}건
                <span v-if="s.warnings" class="log__warn">경고 {{ s.warnings }}</span>
                <span v-if="s.errors" class="log__error">오류 {{ s.errors }}</span>
              </span>
            </button>
          </li>
        </ul>
      </Panel>

      <Panel title="Events" :eyebrow="selected ? `세션 ${selected}` : '상세'" tone="violet">
        <EmptyState v-if="!selected" title="세션을 선택하세요" description="왼쪽에서 세션을 고르면 이벤트가 실행 순서대로 보입니다." />
        <LoadingIndicator v-else-if="detailLoading" label="이벤트 불러오는 중…" />
        <ErrorState v-else-if="detailError" :message="detailError.message" :retryable="false" />
        <template v-else>
          <div class="log__tools">
            <div class="log__tabs" role="group" aria-label="이벤트 종류">
              <button v-for="f in ['ALL', 'RAID', 'AGENT', 'SYSTEM']" :key="f" type="button" class="log__tab" :aria-pressed="filter === f" @click="filter = f">
                {{ f === 'ALL' ? '전체' : f }} <span class="mono">{{ counts[f] }}</span>
              </button>
            </div>
            <div class="log__del">
              <template v-if="confirmDelete">
                <Button variant="danger" :loading="deleting" @click="remove">이 세션 기록 삭제</Button>
                <Button variant="ghost" :disabled="deleting" @click="confirmDelete = false">취소</Button>
              </template>
              <Button v-else variant="danger" @click="confirmDelete = true">세션 삭제</Button>
            </div>
          </div>

          <p v-if="!shown.length" class="log__none">이 종류의 이벤트가 없습니다.</p>
          <ol v-else class="log__events">
            <li v-for="e in shown" :key="e.id" class="log__event" :class="`log__event--${LEVEL[e.level]}`">
              <div class="log__row">
                <span class="mono log__time">{{ formatLogTime(e.timestamp) }}</span>
                <StatusBadge :status="LEVEL[e.level] ?? 'info'" :label="e.level" />
                <span class="log__cat mono" :class="{ 'log__cat--raid': category(e) === 'RAID', 'log__cat--agent': category(e) === 'AGENT' }">{{ category(e) }}</span>
                <span class="mono log__name">{{ e.source }} · {{ e.event }}</span>
                <span v-if="e.duration_ms != null" class="mono log__dur">{{ e.duration_ms }}ms</span>
              </div>
              <p class="log__msg">{{ e.message }}</p>
              <details v-if="Object.keys(e.payload).length" class="log__payload">
                <summary>세부 정보</summary>
                <pre class="mono">{{ JSON.stringify(e.payload, null, 2) }}</pre>
              </details>
            </li>
          </ol>
        </template>
      </Panel>
    </div>
  </div>
</template>

<style scoped>
.log { display: flex; flex-direction: column; gap: var(--s4); max-width: 1280px; }
.log__grid { display: grid; grid-template-columns: minmax(280px, 0.8fr) minmax(0, 1.6fr); gap: var(--s5); align-items: start; }
.log__sessions { display: grid; gap: var(--s2); max-height: 560px; overflow-y: auto; }
.log__session {
  display: grid;
  gap: 2px;
  width: 100%;
  padding: var(--s3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: border-color var(--dur) var(--ease), background-color var(--dur) var(--ease);
}
.log__session:hover { border-color: var(--line-strong); }
.log__session[aria-pressed='true'] { border-color: var(--violet); background: color-mix(in srgb, var(--violet) 12%, transparent); }
.log__id { font-size: 13px; color: var(--cyan); }
.log__now { font-size: 10px; letter-spacing: 0.1em; color: var(--gold); }
.log__when { font-size: 12px; color: var(--text-dim); }
.log__counts { font-size: 12px; color: var(--text-faint); }
.log__warn { margin-left: var(--s2); color: var(--warning); }
.log__error { margin-left: var(--s2); color: var(--danger); }
.log__tools { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: var(--s3); margin-bottom: var(--s4); }
.log__tabs { display: flex; gap: var(--s2); }
.log__tab {
  min-height: 34px;
  padding: 0 var(--s3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-dim);
  cursor: pointer;
  font-size: 13px;
}
.log__tab[aria-pressed='true'] { color: var(--violet); border-color: var(--violet); background: color-mix(in srgb, var(--violet) 12%, transparent); }
.log__del { display: flex; gap: var(--s2); }
.log__none { color: var(--text-dim); font-size: 14px; }
.log__events { display: grid; gap: var(--s2); max-height: 560px; overflow-y: auto; }
.log__event { padding: var(--s3); border-left: 3px solid var(--line-strong); border-radius: 0 var(--radius-sm) var(--radius-sm) 0; background: color-mix(in srgb, var(--void) 40%, transparent); }
.log__event--caution { border-left-color: var(--warning); }
.log__event--failed { border-left-color: var(--danger); }
.log__row { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s2) var(--s3); }
.log__time { font-size: 12px; color: var(--text-faint); }
.log__cat { font-size: 10px; letter-spacing: 0.12em; color: var(--text-faint); }
.log__cat--raid { color: var(--violet); }
.log__cat--agent { color: var(--cyan); }
.log__name { font-size: 12px; color: var(--text-dim); }
.log__dur { margin-left: auto; font-size: 12px; color: var(--gold); }
.log__msg { margin-top: 4px; font-size: 14px; }
.log__payload { margin-top: 4px; font-size: 12px; color: var(--text-dim); }
.log__payload summary { cursor: pointer; }
.log__payload pre { margin: 4px 0 0; padding: var(--s2); overflow-x: auto; border-radius: var(--radius-sm); background: var(--void); font-size: 11px; }

@media (max-width: 1199.98px) {
  .log__grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
