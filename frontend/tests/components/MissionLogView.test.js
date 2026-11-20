import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { deferred } from '../helpers.js'

const logs = vi.hoisted(() => ({ listSessions: vi.fn(), getSession: vi.fn(), deleteSession: vi.fn() }))
const session = vi.hoisted(() => ({ getSessionId: vi.fn() }))
vi.mock('../../src/services/logApi.js', () => logs)
vi.mock('../../src/services/session.js', () => session)

import MissionLogView from '../../src/views/MissionLogView.vue'

const summary = (id, over = {}) => ({ session_id: id, events: 3, started_at: '2026-11-20T01:00:00.000+00:00', warnings: 0, errors: 0, ...over })
const event = (id, name, over = {}) => ({
  id, request_id: 'r1', timestamp: `2026-11-20T01:00:0${id}.000+00:00`, level: 'INFO', source: name.startsWith('raid.') ? 'raid' : 'get_dawn',
  event: name, message: `${name} 메시지`, duration_ms: null, payload: {}, ...over,
})

let wrapper
const mountView = async () => {
  wrapper = mount(MissionLogView)
  await flushPromises()
}
const has = (text) => wrapper.text().includes(text)
const button = (text) => wrapper.findAll('button').find((b) => b.text().includes(text))

beforeEach(() => {
  Object.values(logs).forEach((fn) => fn.mockReset())
  session.getSessionId.mockReset().mockReturnValue('s-mine')
})
afterEach(() => wrapper?.unmount())

describe('Mission Log 목록 상태', () => {
  it('불러오는 동안 로딩을 보여 준다', async () => {
    logs.listSessions.mockReturnValue(deferred().promise)
    await mountView()
    expect(has('기록 불러오는 중')).toBe(true)
  })

  it('기록이 없으면 빈 상태를 보여 주고, 세션을 고르라는 안내가 나온다', async () => {
    logs.listSessions.mockResolvedValue([])
    await mountView()
    expect(has('기록이 없습니다')).toBe(true)
    expect(has('세션을 선택하세요')).toBe(true)
  })

  it('오류는 안전한 문장과 다시 시도로 보여 주고, 다시 시도하면 복구된다', async () => {
    logs.listSessions.mockRejectedValueOnce(Object.assign(new Error('세션을 확인할 수 없습니다. 페이지를 새로고침해 주세요.'), { code: 'UNAUTHORIZED' })).mockResolvedValueOnce([summary('s-mine')])
    await mountView()
    expect(wrapper.find('[role="alert"]').text()).toContain('세션을 확인할 수 없습니다')
    await button('다시 시도').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.log__session')).toHaveLength(1)
  })

  it('서버가 발급한 이 탭의 세션에만 "현재 세션"을 표시하고, 경고·오류 건수를 보여 준다', async () => {
    logs.listSessions.mockResolvedValue([summary('s-mine', { warnings: 2 }), summary('s-other', { errors: 1 })])
    await mountView()
    const rows = wrapper.findAll('.log__session')
    expect(rows[0].text()).toContain('현재 세션')
    expect(rows[0].text()).toContain('경고 2')
    expect(rows[1].text()).not.toContain('현재 세션')
    expect(rows[1].text()).toContain('오류 1')
  })
})

describe('세션 상세', () => {
  beforeEach(() => {
    logs.listSessions.mockResolvedValue([summary('s-mine'), summary('s-old')])
    logs.getSession.mockResolvedValue({ session_id: 's-mine', events: [event(1, 'tool.call'), event(2, 'raid.created', { message: 'Raid #1 저장' }), event(3, 'api.request', { level: 'WARN', source: 'photon', duration_ms: 1200 })] })
  })

  it('raid.* 는 RAID, agent.*·llm.* 는 AGENT, 나머지는 SYSTEM 으로 구분하고 종류별로 걸러 볼 수 있다', async () => {
    logs.getSession.mockResolvedValue({
      session_id: 's-mine',
      events: [event(1, 'tool.call'), event(2, 'raid.created', { message: 'Raid #1 저장' }), event(3, 'api.request', { level: 'WARN', source: 'photon', duration_ms: 1200 }),
        event(4, 'agent.step.start', { message: 'analyze 시작' }), event(5, 'llm.call', { message: 'analyze ok' })],
    })
    await mountView()
    await wrapper.find('.log__session').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.log__tab').map((t) => t.text().replace(/\s+/g, ' '))).toEqual(['전체 5', 'RAID 1', 'AGENT 2', 'SYSTEM 2'])
    expect(wrapper.findAll('.log__event')).toHaveLength(5)
    await wrapper.findAll('.log__tab')[1].trigger('click')
    const shown = wrapper.findAll('.log__event')
    expect(shown).toHaveLength(1)
    expect(shown[0].text()).toContain('Raid #1 저장')
    await wrapper.findAll('.log__tab')[2].trigger('click')
    expect(wrapper.findAll('.log__event').map((e) => e.find('.log__cat').text())).toEqual(['AGENT', 'AGENT'])
    await wrapper.findAll('.log__tab')[3].trigger('click')
    expect(wrapper.findAll('.log__event')).toHaveLength(2)
  })

  it('이벤트에 수준·소요 시간을 보여 준다', async () => {
    await mountView()
    await wrapper.find('.log__session').trigger('click')
    await flushPromises()
    const text = wrapper.text()
    expect(text).toContain('WARN')
    expect(text).toContain('1200ms')
  })

  it('상세를 못 불러오면 오류를 보여 준다 (다른 소유자의 세션은 404 로 보인다)', async () => {
    logs.getSession.mockRejectedValue(Object.assign(new Error('실행 로그가 없습니다.'), { code: 'NOT_FOUND' }))
    await mountView()
    await wrapper.find('.log__session').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('실행 로그가 없습니다.')
    expect(wrapper.findAll('.log__event')).toHaveLength(0)
  })

  it('삭제는 2단계: 확인을 거쳐 지우고 목록을 다시 받으며, 취소하면 지우지 않는다', async () => {
    await mountView()
    await wrapper.find('.log__session').trigger('click')
    await flushPromises()
    await button('세션 삭제').trigger('click')
    await button('취소').trigger('click')
    expect(logs.deleteSession).not.toHaveBeenCalled()

    logs.deleteSession.mockResolvedValue(null)
    logs.listSessions.mockResolvedValueOnce([summary('s-old')])
    await button('세션 삭제').trigger('click')
    await button('이 세션 기록 삭제').trigger('click')
    await flushPromises()
    expect(logs.deleteSession).toHaveBeenCalledWith('s-mine')
    expect(wrapper.findAll('.log__session')).toHaveLength(1)
    expect(has('세션을 선택하세요')).toBe(true) // 지운 세션의 상세는 닫힌다
  })

  it('옛 세션 상세 응답이 늦게 도착해도 지금 고른 세션을 덮어쓰지 않는다', async () => {
    const slow = deferred()
    logs.getSession.mockReset().mockReturnValueOnce(slow.promise).mockResolvedValueOnce({ session_id: 's-old', events: [event(1, 'raid.deleted', { message: '두번째 세션' })] })
    await mountView()
    await wrapper.findAll('.log__session')[0].trigger('click')
    await wrapper.findAll('.log__session')[1].trigger('click')
    await flushPromises()
    slow.resolve({ session_id: 's-mine', events: [event(1, 'tool.call', { message: '첫번째 세션' })] })
    await flushPromises()
    expect(has('두번째 세션')).toBe(true)
    expect(has('첫번째 세션')).toBe(false)
  })
})
