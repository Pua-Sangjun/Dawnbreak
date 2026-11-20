import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ApiError } from '../../src/services/http.js'
import { makeRouter } from '../helpers.js'

const api = vi.hoisted(() => ({ sendMessage: vi.fn(), getRun: vi.fn(), cancelRun: vi.fn(), getHistory: vi.fn(), clearHistory: vi.fn() }))
const intel = vi.hoisted(() => ({ getShow: vi.fn(), getEpisodes: vi.fn() }))
vi.mock('../../src/services/chatApi.js', () => api)
vi.mock('../../src/services/intelApi.js', () => intel)
vi.mock('../../src/services/raidStoreApi.js', () => ({ getRaid: vi.fn() }))

import ConsoleView from '../../src/views/ConsoleView.vue'
import AgentSteps from '../../src/components/chat/AgentSteps.vue'
import { useRaidDraft } from '../../src/composables/useRaidDraft.js'

const STEPS = ['analyze', 'plan', 'execute', 'judge', 'respond']
const run = (status, steps = {}, extra = {}) => ({
  id: 'run-1', status, updated_at: 'x', replans: [], tool_calls: [],
  steps: STEPS.map((name) => ({ name, status: steps[name] ?? 'pending', attempts: 1, duration_ms: steps[name] === 'done' ? 12 : null, summary: null })), ...extra,
})
const judgement = (over = {}) => ({
  verdict: 'SUCCESS', place: { resolved_name: 'Seoul', tz: 'Asia/Seoul', lat: 37.5, lon: 127 }, start_provided: true, total_runtime_min: 157, episode_count: 3,
  excluded: [], timeline: [], caution_min: 30, start_at: '2026-11-20T23:00:00+09:00', finish_at: '2026-11-21T01:37:00+09:00', sunrise_at: '2026-11-21T07:17:38+09:00',
  latest_start_at: '2026-11-21T04:40:00+09:00', safe_start_at: '2026-11-21T04:10:00+09:00', time_to_sunrise_min: 497, buffer_min: 340, warnings: [], sources: [], ...over,
})
const assistant = (id, text, card = null, kind = 'info') => ({ id, role: 'assistant', text, kind, card })
const user = (id, text) => ({ id, role: 'user', text, kind: 'user', card: null })

let wrapper, router
const mountView = async () => {
  router = makeRouter()
  wrapper = mount(ConsoleView, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}
const input = () => wrapper.find('textarea')
const press = (init) => input().trigger('keydown', init)

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset())
  api.getHistory.mockResolvedValue({ messages: [], active_run: null })
  intel.getShow.mockReset().mockResolvedValue({ show_id: 2993, title: 'Stranger Things', seasons: [{ season: 1, episode_count: 8 }] })
  intel.getEpisodes.mockReset().mockResolvedValue({ episodes: [1, 2, 3, 4].map((n) => ({ season: 1, number: n, name: `E${n}`, runtime: 50 + n })) })
  useRaidDraft().reset()
})
afterEach(() => wrapper?.unmount())

describe('빈 상태와 입력', () => {
  it('대화가 없으면 예시를 보여 주고, 예시를 누르면 입력칸만 채운다 (바로 보내지 않는다)', async () => {
    await mountView()
    const examples = wrapper.findAll('.con__ex')
    expect(examples.length).toBeGreaterThan(0)
    await examples[0].trigger('click')
    expect(input().element.value).toBe(examples[0].text())
    expect(api.sendMessage).not.toHaveBeenCalled()
  })

  it('입력칸에 접근 가능한 이름이 있고 길이 제한이 걸려 있다', async () => {
    await mountView()
    expect(wrapper.find('label[for="con-input"]').exists()).toBe(true)
    expect(input().attributes('id')).toBe('con-input')
    expect(input().attributes('maxlength')).toBe('1000')
  })

  it('입력이 비어 있으면 전송 버튼이 비활성이다', async () => {
    await mountView()
    const send = wrapper.findAll('button').find((b) => b.text() === '전송')
    expect(send.attributes('disabled')).toBeDefined()
    await input().setValue('안녕')
    expect(send.attributes('disabled')).toBeUndefined()
  })
})

describe('키보드', () => {
  beforeEach(() => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running', { analyze: 'running' }))
  })

  it('Enter 는 전송하고 입력칸을 비운다', async () => {
    await mountView()
    await input().setValue('내일 서울')
    await press({ key: 'Enter' })
    await flushPromises()
    expect(api.sendMessage).toHaveBeenCalledWith('내일 서울')
    expect(input().element.value).toBe('')
  })

  it('Shift+Enter 는 줄바꿈이라 전송하지 않는다', async () => {
    await mountView()
    await input().setValue('두 줄')
    await press({ key: 'Enter', shiftKey: true })
    expect(api.sendMessage).not.toHaveBeenCalled()
  })

  it('한글 조합 중의 Enter 는 전송하지 않는다 (IME)', async () => {
    await mountView()
    await input().setValue('한글')
    await press({ key: 'Enter', isComposing: true })
    expect(api.sendMessage).not.toHaveBeenCalled()
  })
})

describe('진행 상태', () => {
  it('서버가 알려 준 단계 상태와 소요 시간을 그대로 보여 준다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running', { analyze: 'done', plan: 'done', execute: 'running' }, {
      tool_calls: [{ tool: 'search_candidates', ok: true, code: null, duration_ms: 130, reused: false }, { tool: 'search_candidates', ok: true, code: null, duration_ms: 0, reused: true }],
      replans: [{ n: 1, reason: 'upstream_error', tool: 'get_show_details' }],
    }))
    await mountView()
    await input().setValue('요청')
    await press({ key: 'Enter' })
    await flushPromises()
    const items = wrapper.findAll('.steps__item')
    expect(items.map((i) => i.classes().find((c) => c.startsWith('steps__item--')))).toEqual(['steps__item--done', 'steps__item--done', 'steps__item--running', 'steps__item--pending', 'steps__item--pending'])
    expect(items[0].text()).toContain('12ms')
    expect(wrapper.text()).toContain('재계획 1/3')
    expect(wrapper.text()).toContain('재사용')
    const send = wrapper.findAll('button').find((b) => b.text().includes('처리 중'))
    expect(send.attributes('aria-busy')).toBe('true')
    expect(input().attributes('disabled')).toBeDefined()
    expect(wrapper.findAll('button').some((b) => b.text() === '취소')).toBe(true)
  })

  it('취소 버튼은 실행 취소를 요청한다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running'))
    api.cancelRun.mockResolvedValue({ cancelled: true })
    await mountView()
    await input().setValue('요청')
    await press({ key: 'Enter' })
    await flushPromises()
    await wrapper.findAll('button').find((b) => b.text() === '취소').trigger('click')
    expect(api.cancelRun).toHaveBeenCalledWith('run-1')
  })

  it('실행 전에는 단계가 아직 없다고 안내한다', async () => {
    await mountView()
    expect(wrapper.text()).toContain('실제 진행 상태로 표시됩니다')
  })
})

describe('결과 카드', () => {
  it('판정 카드는 서버가 계산한 값을 그대로 보여 준다', async () => {
    api.getHistory.mockResolvedValue({
      messages: [user('m-1', '질문'), assistant('m-2', '답변 본문', { type: 'verdict', verdict: 'SUCCESS', title: 'Stranger Things · 시즌 1', judgement: judgement() }, 'verdict')],
      active_run: null,
    })
    await mountView()
    expect(wrapper.text()).toContain('Stranger Things · 시즌 1')
    expect(wrapper.text()).toContain('Raid Cleared')
    expect(wrapper.text()).toContain('2시간 37분')
  })

  it('실패 판정은 Sunrise Breach 로 보인다', async () => {
    api.getHistory.mockResolvedValue({
      messages: [assistant('m-2', '본문', { type: 'verdict', verdict: 'FAILED', title: 'T', judgement: judgement({ verdict: 'FAILED', buffer_min: -45 }) }, 'verdict')], active_run: null,
    })
    await mountView()
    expect(wrapper.text()).toContain('Sunrise Breach')
  })

  it('선택지를 누르면 그 값이 다음 메시지로 전송된다', async () => {
    api.getHistory.mockResolvedValue({
      messages: [assistant('m-2', '어떤 작품인가요?', { type: 'clarify', missing: [], options: [{ label: 'Stranger Things (2016)', value: 'Stranger Things (2016)' }, { label: 'Stranger Things: Tales', value: 'Stranger Things: Tales' }] }, 'clarify')],
      active_run: null,
    })
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running'))
    await mountView()
    const options = wrapper.findAll('.msg__opt')
    expect(options).toHaveLength(2)
    await options[0].trigger('click')
    await flushPromises()
    expect(api.sendMessage).toHaveBeenCalledWith('Stranger Things (2016)')
  })

  it('오류 메시지는 서버가 만든 문장으로 보인다 (내부 정보 없음)', async () => {
    api.getHistory.mockResolvedValue({ messages: [assistant('m-2', '응답이 너무 오래 걸려 중단했어요.', null, 'error')], active_run: null })
    await mountView()
    expect(wrapper.find('.msg--error').text()).toContain('중단했어요')
  })
})

describe('오류와 재시도', () => {
  it('전송 실패 시 오류 상태와 다시 시도 버튼을 보이고, 입력을 되돌려 준다', async () => {
    api.sendMessage.mockRejectedValueOnce(new ApiError(503, 'BUSY', '지금 요청이 많아요. 잠시 후 다시 시도해 주세요.'))
    await mountView()
    await input().setValue('요청')
    await press({ key: 'Enter' })
    await flushPromises()
    expect(wrapper.text()).toContain('지금 요청이 많아요')
    expect(input().element.value).toBe('요청')
    expect(wrapper.find('.msg--failed').exists()).toBe(true)
  })

  it('기록을 못 불러오면 오류를 보인다', async () => {
    api.getHistory.mockRejectedValue(new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.'))
    await mountView()
    expect(wrapper.text()).toContain('서버에 연결하지 못했습니다.')
  })
})

describe('AgentSteps', () => {
  it('재계획 사유를 사람이 읽을 수 있게 보여 준다', () => {
    const w = mount(AgentSteps, { props: { run: run('running', {}, { replans: [{ n: 2, reason: 'no_result_next_query', tool: 'search_candidates' }] }) } })
    expect(w.text()).toContain('다른 검색어')
    expect(w.find('ol').attributes('aria-label')).toBe('Agent 실행 단계')
  })
})

describe('Raid Setup 으로 이어가기', () => {
  const handoff = (over = {}) => ({ show_id: 2993, title: 'Stranger Things', season: 1, episodes: [1, 2, 3], area: 'Seoul', lat: 37.57, lon: 126.98, date: '2026-11-21', start: '23:00', ...over })
  const withCard = (draft) => api.getHistory.mockResolvedValue({
    messages: [assistant('m-2', '본문', { type: 'verdict', verdict: 'SUCCESS', title: 'Stranger Things · 시즌 1', judgement: judgement(), draft }, 'verdict')], active_run: null,
  })
  const goButton = () => wrapper.find('.msg__go')

  it('초안이 있으면 버튼이 보이고, 누르면 Setup 이 이어받아 /setup 으로 이동한다', async () => {
    withCard(handoff())
    await mountView()
    await goButton().trigger('click')
    await flushPromises()
    const d = useRaidDraft()
    expect(router.currentRoute.value.path).toBe('/setup')
    expect(d.mode.value).toBe('new')
    expect(d.draft).toMatchObject({ raidId: null, date: '2026-11-21', start: '23:00', place: { name: 'Seoul', lat: 37.57, lon: 126.98 } })
    expect(d.selectedList.value.map((e) => e.number)).toEqual([1, 2, 3])
    expect(d.selectedList.value.map((e) => e.runtime)).toEqual([51, 52, 53]) // 러닝타임은 서버(Intel)에서 다시 불러온 값
    expect(d.dirty.value).toBe(true)
  })

  it('시작 시각이 없어 초안이 없으면 버튼 대신 안내를 보여 준다', async () => {
    withCard(null)
    await mountView()
    expect(goButton().exists()).toBe(false)
    expect(wrapper.find('.msg__hint').text()).toContain('시작 시각')
  })

  it('기존 변경이 있을 때 사용자가 거절하면 아무것도 바꾸지 않는다', async () => {
    const d = useRaidDraft()
    d.toggle({ season: 1, number: 9, name: '내 작업', runtime: 40 })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    withCard(handoff())
    await mountView()
    await goButton().trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/')
    expect(d.selectedList.value.map((e) => e.name)).toEqual(['내 작업'])
    expect(intel.getShow).not.toHaveBeenCalled()
  })

  it('수정 중이던 저장된 Raid 는 덮어쓰지 않고 새 Raid 로 시작한다', async () => {
    const d = useRaidDraft()
    d.draft.raidId = 7 // 수정 모드 (변경 없음 상태)
    withCard(handoff())
    await mountView()
    await goButton().trigger('click')
    await flushPromises()
    expect(d.draft.raidId).toBeNull()
    expect(d.mode.value).toBe('new')
  })

  it('요청한 에피소드를 하나라도 못 찾으면 일부만 넘기지 않고 이유를 보여 준다', async () => {
    withCard(handoff({ episodes: [1, 9] }))
    await mountView()
    await goButton().trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/')
    expect(wrapper.find('[role="alert"].con__handoff').text()).toContain('9화')
    expect(useRaidDraft().selectedList.value).toEqual([])
  })
})

describe('복원된 맥락과 검증·진단 표시', () => {
  it('서버가 기억하는 조건이 있으면 이어서 말하면 된다고 알려 준다', async () => {
    api.getHistory.mockResolvedValue({ messages: [], active_run: null, context: { show_query: 'Stranger Things', season: 1, place_query: 'Seoul', date: '2026-11-21', start: '23:00' } })
    await mountView()
    expect(wrapper.find('.con__ctx').text()).toContain('Stranger Things · 시즌 1 · Seoul · 2026-11-21 · 23:00')
  })

  it('기억하는 조건이 없으면 안내를 보이지 않는다', async () => {
    api.getHistory.mockResolvedValue({ messages: [], active_run: null, context: {} })
    await mountView()
    expect(wrapper.find('.con__ctx').exists()).toBe(false)
  })

  const withInspection = (inspection, diagnosis = null) => mount(AgentSteps, { props: { run: run('completed', {}, { inspection, diagnosis }) } })

  it('이상 징후는 규칙 판정으로, 진단은 참고용으로 구분해서 보여 준다', () => {
    const w = withInspection({ status: 'anomaly', reason: null, findings: [{ rule: 'repeated_tool_call', tool: 'search_candidates', count: 4 }] }, { status: 'ok', text: '같은 호출이 반복되었습니다.' })
    expect(w.text()).toContain('이상 징후')
    expect(w.text()).toContain('같은 Tool·같은 입력 반복 호출')
    expect(w.find('.steps__diag').text()).toContain('참고용')
    expect(w.find('.steps__diag').text()).toContain('같은 호출이 반복되었습니다.')
  })

  it('진단이 실패해도 규칙 판정은 그대로 보인다', () => {
    const w = withInspection({ status: 'anomaly', reason: null, findings: [{ rule: 'excessive_replanning', tool: null, count: 3 }] }, { status: 'failed', error_code: 'TIMEOUT' })
    expect(w.text()).toContain('재계획 과다')
    expect(w.find('.steps__diag').text()).toContain('진단을 가져오지 못했습니다')
  })

  it('근거가 없으면 "이상 없음"이 아니라 "판정 불가"로 보인다', () => {
    const w = withInspection({ status: 'not_evaluable', reason: '이 실행의 계획 이벤트가 없어 판정할 수 없습니다', findings: [] })
    expect(w.text()).toContain('판정 불가')
    expect(w.text()).not.toContain('이상 없음')
  })

  it('정상 실행에는 진단 영역이 없다', () => {
    const w = withInspection({ status: 'ok', reason: null, findings: [] })
    expect(w.text()).toContain('이상 없음')
    expect(w.find('.steps__diag').exists()).toBe(false)
  })
})
