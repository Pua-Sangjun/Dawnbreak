<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useRaidDraft } from '../composables/useRaidDraft'
import { useRaidList } from '../composables/useRaidList'
import { getNextSunrise } from '../services/raidApi'
import { formatClock, formatDate, formatDateTime, toMs } from '../utils/time'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import Countdown from '../components/ui/Countdown.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import PlacePicker from '../components/raid/PlacePicker.vue'

// Command Center: 현재 시각과 다음 일출, 활성 Raid, 새 Raid 시작, 최근 기록.
// 활성 Raid = 예상 종료 시각이 지금 이후인 저장된 Raid.
const router = useRouter()
const { reset } = useRaidDraft()
const { raids, loading: raidsLoading, error: raidsError, load: loadRaids } = useRaidList()

// 기준 도시는 이 브라우저에 저장한다. 처음에는 서울(기본값)이며 Commander 가 바꿀 수 있다.
const HOME_KEY = 'dawnbreak.home'
const DEFAULT_HOME = { name: 'Seoul', lat: 37.5667, lon: 126.9783 }
function readHome() {
  try {
    const saved = JSON.parse(localStorage.getItem(HOME_KEY))
    if (saved && typeof saved.lat === 'number' && typeof saved.lon === 'number' && saved.name) return saved
  } catch {
    /* 저장소를 못 읽으면 기본값 */
  }
  return DEFAULT_HOME
}
const home = ref(readHome())
const changingHome = ref(false)

const sun = ref(null)
const sunLoading = ref(true)
const sunError = ref(null)
const now = ref(Date.now())

let clock = null
let sunSeq = 0
let refetch = null

async function loadSun() {
  const mine = ++sunSeq
  sunLoading.value = true
  try {
    const data = await getNextSunrise({ lat: home.value.lat, lon: home.value.lon })
    if (mine !== sunSeq) return
    sun.value = data
    sunError.value = null
  } catch (e) {
    if (mine !== sunSeq) return
    sun.value = null
    sunError.value = e
  } finally {
    if (mine === sunSeq) sunLoading.value = false
  }
}

watch(home, (value) => {
  try {
    localStorage.setItem(HOME_KEY, JSON.stringify(value))
  } catch {
    /* 저장하지 못해도 화면은 동작한다 */
  }
  changingHome.value = false
  loadSun()
})

onMounted(() => {
  clock = setInterval(() => (now.value = Date.now()), 1000)
  loadSun()
  loadRaids()
})
onUnmounted(() => {
  clearInterval(clock)
  clearTimeout(refetch)
})

// 일출 시각이 지나면 잠시 뒤 '다음' 일출을 다시 받는다
const onSunrise = () => {
  clearTimeout(refetch)
  refetch = setTimeout(loadSun, 3000)
}

const tz = computed(() => sun.value?.tz)
const active = computed(() =>
  raids.value.filter((r) => toMs(r.analysis.finish_at) > now.value).sort((a, b) => toMs(a.analysis.start_at) - toMs(b.analysis.start_at)),
)
const nextRaid = computed(() => active.value[0] ?? null)
const recent = computed(() => [...raids.value].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 5))

const STATUS = { SUCCESS: 'success', CAUTION: 'caution', FAILED: 'failed' }
const at = (raid, iso) => formatDateTime(iso, raid.tz)

function launch() {
  reset()
  router.push('/setup')
}
</script>

<template>
  <div class="cc">
    <SectionHeader eyebrow="Command Center" title="Commander, 오늘 밤의 Raid" description="일출까지 남은 시간과 예정된 Raid를 한눈에 확인합니다." />

    <div class="cc__grid">
      <Panel class="cc__time" tone="gold" title="Sunrise" eyebrow="Time & Dawn">
        <LoadingIndicator v-if="sunLoading && !sun" label="다음 일출 조회 중…" />
        <ErrorState v-else-if="sunError" title="일출 정보를 가져오지 못했습니다" :message="sunError.message" @retry="loadSun" />
        <div v-else class="cc__clock">
          <p class="cc__now mono" aria-label="현재 시각">{{ formatClock(now, tz) }}</p>
          <p class="cc__date">{{ formatDate(now, tz) }} · {{ home.name }}<small class="mono"> {{ tz }}</small></p>
          <Countdown :target="sun.sunrise_at" label="NEXT SUNRISE T-MINUS" @expired="onSunrise" />
          <p class="cc__sunat mono">다음 일출 {{ formatDateTime(sun.sunrise_at, tz) }}</p>
        </div>
        <template #footer>
          <div class="cc__home">
            <Button variant="ghost" @click="changingHome = !changingHome">{{ changingHome ? '닫기' : '기준 도시 변경' }}</Button>
            <PlacePicker v-if="changingHome" v-model="home" />
          </div>
        </template>
      </Panel>

      <Panel class="cc__launch" tone="cyan" title="Commander" eyebrow="Launch">
        <p class="cc__pitch">작품과 에피소드를 고르면 일출 전에 끝낼 수 있는지 계산합니다.</p>
        <Button class="cc__go" @click="launch">새 Raid 시작</Button>
        <p class="cc__links"><RouterLink to="/intel">Intel Database에서 작품 찾기 →</RouterLink></p>
      </Panel>

      <Panel class="cc__active" tone="violet" title="Active Raids" eyebrow="예정 · 진행 중">
        <LoadingIndicator v-if="raidsLoading && !raids.length" label="Raid 불러오는 중…" />
        <ErrorState v-else-if="raidsError" :message="raidsError.message" @retry="loadRaids" />
        <EmptyState v-else-if="!nextRaid" title="활성 Raid가 없습니다" description="종료 시각이 아직 지나지 않은 저장된 Raid가 없습니다." />
        <div v-else class="cc__next">
          <p class="cc__count mono">활성 {{ active.length }}건</p>
          <div class="cc__nexthead">
            <strong>{{ nextRaid.title }}</strong>
            <StatusBadge :status="STATUS[nextRaid.analysis.verdict] ?? 'idle'" />
          </div>
          <p class="mono cc__meta">{{ at(nextRaid, nextRaid.analysis.start_at) }} → {{ at(nextRaid, nextRaid.analysis.finish_at) }} · {{ nextRaid.area }}</p>
          <RouterLink :to="{ path: '/analysis', query: { raid: nextRaid.id } }" class="cc__link">분석 보기 →</RouterLink>
        </div>
      </Panel>

      <Panel class="cc__recent" title="Recent Raids" eyebrow="최근 기록">
        <EmptyState v-if="!raidsLoading && !recent.length && !raidsError" title="기록이 없습니다" description="저장한 Raid가 여기에 나타납니다." />
        <ul v-else class="cc__recentlist">
          <li v-for="r in recent" :key="r.id">
            <RouterLink class="cc__recentitem" :to="{ path: '/analysis', query: { raid: r.id } }">
              <span class="cc__rtitle">{{ r.title }}</span>
              <StatusBadge :status="STATUS[r.analysis.verdict] ?? 'idle'" />
            </RouterLink>
          </li>
        </ul>
      </Panel>
    </div>
  </div>
</template>

<style scoped>
.cc { display: flex; flex-direction: column; gap: var(--s4); max-width: 1200px; }
.cc__grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s5); }
.cc__time { grid-row: span 2; }
.cc__clock { display: flex; flex-direction: column; gap: var(--s3); }
.cc__now { font-size: clamp(40px, 7vw, 64px); font-weight: 600; line-height: 1; color: var(--text); }
.cc__date { color: var(--text-dim); }
.cc__date small { margin-left: var(--s2); color: var(--text-faint); font-size: 11px; }
.cc__recent { grid-column: 1 / -1; }
.cc__sunat { font-size: 13px; color: var(--gold); }
.cc__home { display: grid; gap: var(--s3); }
.cc__pitch { color: var(--text-dim); font-size: 14px; margin-bottom: var(--s4); }
.cc__go { min-height: 52px; width: 100%; font-size: 16px; }
.cc__links { margin-top: var(--s3); font-size: 13px; }
.cc__links a, .cc__link { color: var(--cyan); }
.cc__links a:hover, .cc__link:hover { text-decoration: underline; }
.cc__next { display: grid; gap: var(--s2); }
.cc__count { font-size: 12px; color: var(--violet); }
.cc__nexthead { display: flex; align-items: center; flex-wrap: wrap; gap: var(--s3); }
.cc__nexthead strong { font-family: var(--font-head); font-size: 18px; }
.cc__meta { font-size: 12px; color: var(--text-dim); }
.cc__recentlist { display: grid; gap: var(--s2); }
.cc__recentitem {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--s3);
  min-height: 44px;
  padding: 0 var(--s3);
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  transition: border-color var(--dur) var(--ease), background-color var(--dur) var(--ease);
}
.cc__recentitem:hover { border-color: var(--cyan); background: color-mix(in srgb, var(--cyan) 6%, transparent); }
.cc__rtitle { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

@media (max-width: 1199.98px) {
  .cc__grid { grid-template-columns: minmax(0, 1fr); }
  .cc__time { grid-row: auto; }
}
</style>
