import { computed, reactive, ref } from 'vue'
import { getRaid } from '../services/raidStoreApi'
import { todayString } from '../utils/time'
import { useShowCatalog } from './useShowCatalog'

// 만들고 있는 Raid(초안). Raid Setup 과 Raid Analysis 가 같은 상태를 본다 (모듈 전체에서 하나).
// 시작 날짜·시각은 '선택한 도시의 현지 시각'이다 (브라우저 시간대가 아니다).
//
// 모드 (draft.raidId 로 구분):
//   new  — 아직 저장하지 않은 새 Raid. 메뉴를 오가도 메모리에 남는다 (덮어쓸 대상이 없다).
//   edit — 저장된 Raid 를 고치는 중. 저장하면 그 Raid 를 덮어쓴다.
// 수정 모드는 Setup/Analysis 밖으로 나가면 버려진다 (변경이 있으면 확인). 그래서 새로 연 /setup 이 수정 상태를 이어받지 않는다.
// 새로고침하면 메모리 상태가 사라지고, ?raid=ID 로 열었다면 저장된 값으로 다시 시작한다.

const catalog = useShowCatalog()

export const DRAFT_ROUTES = ['/setup', '/analysis'] // 같은 초안을 쓰는 화면들
export const LEAVE_MESSAGE = '저장하지 않은 변경이 있습니다. 변경을 버리고 나가시겠습니까?'
export const DISCARD_MESSAGE = '저장하지 않은 변경이 사라집니다. 계속할까요?'

const blank = () => ({
  raidId: null,
  title: '',
  selected: {}, // { [키]: 에피소드 } — 시즌을 넘나들며 고를 수 있다
  place: null, // { name, lat, lon }
  date: todayString(),
  start: '23:00',
})
const draft = reactive(blank())

export const episodeKey = (e) => `${e.season}:${e.number ?? e.name}`

const byOrder = (a, b) => a.season - b.season || (a.number ?? Infinity) - (b.number ?? Infinity)
const selectedList = computed(() => Object.values(draft.selected).sort(byOrder))
// 표시용 미리보기 합계. 판정 카드의 총 러닝타임은 서버 값만 쓴다.
const previewTotalMin = computed(() => selectedList.value.reduce((sum, e) => sum + (e.runtime ?? 0), 0))

// ---- 변경 감지: 마지막으로 불러오거나 저장한 값(baseline)과 지금 값이 다른가 ----
const signature = () =>
  JSON.stringify({
    title: draft.title.trim(),
    place: draft.place ? [draft.place.name, draft.place.lat, draft.place.lon] : null,
    date: draft.date,
    start: draft.start,
    episodes: selectedList.value.map(episodeKey),
  })
const baseline = ref('')
const markClean = () => {
  baseline.value = signature()
}
markClean()

const mode = computed(() => (draft.raidId == null ? 'new' : 'edit'))
const dirty = computed(() => signature() !== baseline.value)
// 새로고침·탭 닫기 경고 대상: 수정 중인 변경, 또는 에피소드를 고른 새 Raid
const hasUnsavedWork = computed(() => dirty.value && (draft.raidId != null || selectedList.value.length > 0))

function reset() {
  Object.assign(draft, blank())
  catalog.clear()
  markClean()
}

async function startWithShow(summary, season = null) {
  reset()
  draft.title = summary.title ?? summary.name ?? ''
  markClean() // 작품 이름으로 채운 기본 제목은 '변경'이 아니다
  await catalog.openShow(summary, season)
}

async function changeShow(summary) {
  // 작품을 바꾸면 이전 작품의 에피소드 선택은 비운다 (제목·장소·시각은 유지)
  draft.selected = {}
  draft.title = summary.title ?? summary.name ?? ''
  await catalog.openShow(summary)
}

function toggle(episode) {
  if (episode.runtime == null) return // 러닝타임을 모르는 에피소드는 고를 수 없다
  const key = episodeKey(episode)
  if (draft.selected[key]) delete draft.selected[key]
  else draft.selected[key] = episode
}

function selectSeason(season, on) {
  for (const e of catalog.state.episodesBySeason[season] ?? []) {
    if (e.runtime == null) continue
    if (on) draft.selected[episodeKey(e)] = e
    else delete draft.selected[episodeKey(e)]
  }
}

// ---- Console(Agent)이 만든 초안 넘겨받기 ----
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/
const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/
const isInt = (n, min, max) => Number.isInteger(n) && n >= min && n <= max

// Agent 가 준 값을 그대로 믿지 않고 형식을 다시 확인한다. 문제가 있으면 사유 문장, 없으면 null.
export function handoffProblem(h) {
  if (!h || typeof h !== 'object') return '넘겨받을 Raid 초안이 없습니다.'
  if (!isInt(h.show_id, 1, 1e9) || !isInt(h.season, 1, 100)) return '작품 또는 시즌 정보가 올바르지 않습니다.'
  if (!Array.isArray(h.episodes) || !h.episodes.length || !h.episodes.every((n) => isInt(n, 1, 500))) return '에피소드 정보가 올바르지 않습니다.'
  if (typeof h.area !== 'string' || !h.area.trim() || !Number.isFinite(h.lat) || !Number.isFinite(h.lon) || Math.abs(h.lat) > 90 || Math.abs(h.lon) > 180) return '도시 정보가 올바르지 않습니다.'
  if (!DATE_RE.test(h.date ?? '') || !TIME_RE.test(h.start ?? '')) return '날짜 또는 시작 시각이 올바르지 않습니다.'
  return null
}

// Console 에서 만든 초안으로 새 Raid 를 시작한다. 항상 '새 Raid' 모드로 시작하므로 저장된 Raid 를 덮어쓸 수 없다.
// 에피소드·러닝타임은 Agent 가 준 값이 아니라 서버(Intel)에서 다시 불러온 값을 쓰고, 하나라도 못 찾으면 일부만 넘기지 않고 실패로 처리한다.
// 호출하기 전에 confirmDiscard() 로 기존 변경을 버려도 되는지 물어야 한다.
async function startFromAgent(handoff) {
  const problem = handoffProblem(handoff)
  if (problem) return { ok: false, reason: problem }
  reset()
  draft.title = String(handoff.title ?? '').slice(0, 200)
  draft.place = { name: handoff.area.trim(), lat: handoff.lat, lon: handoff.lon }
  draft.date = handoff.date
  draft.start = handoff.start
  await catalog.openShow({ show_id: handoff.show_id, title: handoff.title }, handoff.season)
  const episodes = catalog.state.episodesBySeason[handoff.season] ?? []
  const wanted = [...new Set(handoff.episodes)]
  const found = episodes.filter((e) => wanted.includes(e.number) && e.runtime != null)
  if (catalog.state.error || found.length !== wanted.length) {
    const gone = wanted.filter((n) => !found.some((e) => e.number === n))
    reset() // 반쯤 채워진 초안을 남기지 않는다
    return { ok: false, reason: catalog.state.error ? '작품 정보를 불러오지 못했습니다.' : `${gone.join(', ')}화의 러닝타임을 불러오지 못했습니다.` }
  }
  draft.selected = Object.fromEntries(found.map((e) => [episodeKey(e), e]))
  return { ok: true } // 기준값(baseline)은 그대로 둔다 → '저장하지 않은 변경'으로 취급된다
}

// 저장된 Raid 를 불러와 수정·분석할 수 있게 초안으로 만든다 (수정 모드)
async function loadRaid(id) {
  const raid = await getRaid(id)
  Object.assign(draft, blank(), {
    raidId: raid.id,
    title: raid.title,
    place: { name: raid.area, lat: raid.lat, lon: raid.lon },
    date: raid.date,
    start: raid.start,
    selected: Object.fromEntries(raid.episodes.filter((e) => e.runtime != null).map((e) => [episodeKey(e), e])),
  })
  catalog.clear()
  markClean()
  if (raid.show_id != null) catalog.openShow({ show_id: raid.show_id, title: raid.title })
  return raid
}

// 같은 내용을 '새 Raid'로 저장하려고 수정 모드에서 떨어져 나온다 (기존 Raid 는 그대로 남는다)
function detach() {
  draft.raidId = null
}

// 저장에 성공하면 그 Raid 가 현재 수정 대상이 되고, 변경 없음 상태가 된다
function markSaved(raid) {
  draft.raidId = raid.id
  markClean()
}

// 변경을 버려도 되는가. 변경이 없으면 묻지 않는다.
function confirmDiscard(confirmFn = (message) => window.confirm(message)) {
  return !dirty.value || confirmFn(DISCARD_MESSAGE)
}

// 화면을 떠나도 되는가 (라우터 가드에서 쓴다). true 면 이동, false 면 취소.
//  - 새 Raid 모드, 또는 Setup↔Analysis 이동: 그대로 허용 (초안 유지)
//  - 수정 모드에서 다른 화면으로: 변경이 있으면 확인하고, 허용하면 수정 초안을 버린다
function guardLeave(toPath, confirmFn = (message) => window.confirm(message)) {
  if (draft.raidId == null || DRAFT_ROUTES.includes(toPath)) return true
  if (dirty.value && !confirmFn(LEAVE_MESSAGE)) return false
  reset()
  return true
}

// 서버(분석·저장)로 보내는 값. 좌표를 같이 보내 서버가 도시를 다시 찾지(Photon) 않게 한다.
function payload() {
  return {
    title: draft.title.trim() || catalog.state.show?.name || '',
    show_id: catalog.state.show?.id ?? null,
    area: draft.place?.name ?? '',
    lat: draft.place?.lat ?? null,
    lon: draft.place?.lon ?? null,
    date: draft.date,
    start: draft.start,
    episodes: selectedList.value.map(({ season, number, name, runtime }) => ({ season, number, name, runtime })),
  }
}

export function useRaidDraft() {
  return {
    draft, catalog, catalogState: catalog.state, selectedList, previewTotalMin,
    mode, dirty, hasUnsavedWork,
    reset, startWithShow, startFromAgent, changeShow, toggle, selectSeason, loadRaid, detach, markSaved, confirmDiscard, guardLeave, payload,
  }
}
