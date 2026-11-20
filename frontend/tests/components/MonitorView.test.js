import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { deferred } from '../helpers.js'

const api = vi.hoisted(() => ({ getMonitorSummary: vi.fn() }))
vi.mock('../../src/services/monitorApi.js', () => api)

import MonitorView from '../../src/views/MonitorView.vue'

const hour = (h, requests = 0, failures = 0) => ({ hour_start: `2026-11-20T${String(h).padStart(2, '0')}:00:00+00:00`, requests, failures })
const apiRow = (source, over = {}) => ({
  source, state: 'healthy', reasons: [], requests: 12, success: 12, failures: 0, unavailable: 0, success_rate: 1, failure_rate: 0,
  status_codes: { 200: 12 }, avg_ms: 120, p95_ms: 240, last_success_at: '2026-11-20T12:00:00.000+00:00', last_failure_at: null,
  series: [hour(10, 4), hour(11, 8)], ...over,
})
const summary = (over = {}) => ({
  generated_at: '2026-11-20T12:30:00+00:00', window: { hours: 24, since: '2026-11-19T13:00:00+00:00', until: '2026-11-20T12:30:00+00:00' },
  overall: 'ok', totals: { requests: 30, failures: 2 },
  apis: [apiRow('tvmaze'), apiRow('sunrise-sunset'), apiRow('open-meteo'), apiRow('photon')],
  hourly: [hour(10, 10), hour(11, 20, 2)], recent_errors: [],
  anomalies: [],
  not_evaluable: [
    { rule: 'excessive_replanning', label: '재계획 과다 (F3020)', reason: 'Agent 계획·재계획 이벤트가 아직 발행되지 않아 판정할 수 없습니다 (F3005~F3011 미구현)' },
    { rule: 'unplanned_tool_call', label: '계획에 없던 Tool 호출 (F3020)', reason: 'Agent 계획·재계획 이벤트가 아직 발행되지 않아 판정할 수 없습니다 (F3005~F3011 미구현)' },
  ],
  diagnosis: { available: false, reason: 'LLM 미연결 — 규칙 판정만 제공합니다' },
  retention: { max_age_days: 30, max_events: 50000, events: 1234, oldest_at: '2026-11-01T00:00:00.000+00:00', newest_at: '2026-11-20T12:00:00.000+00:00', last_prune: null },
  definitions: { measured_from: 'api.request 이벤트 — 실제로 나간 외부 API 호출 (서버 캐시 적중은 포함하지 않음)', success: 'HTTP 상태 < 400', unavailable: '429, 5xx, 598, 599', min_samples: 5 },
  ...over,
})

let wrapper
const mountView = async () => {
  wrapper = mount(MonitorView)
  await flushPromises()
}
const has = (text) => wrapper.text().includes(text)
const card = (name) => wrapper.findAll('.panel').find((p) => p.text().includes(name))

beforeEach(() => {
  api.getMonitorSummary.mockReset()
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
})
afterEach(() => {
  wrapper?.unmount()
  vi.useRealTimers()
})

describe('System Monitor 상태', () => {
  it('불러오는 동안 로딩을 보여 준다', async () => {
    api.getMonitorSummary.mockReturnValue(deferred().promise)
    await mountView()
    expect(has('집계 불러오는 중')).toBe(true)
  })

  it('처음부터 실패하면 오류와 다시 시도를 보여 주고, 다시 시도하면 복구된다', async () => {
    api.getMonitorSummary.mockRejectedValueOnce(Object.assign(new Error('서버가 응답하지 않습니다.'), { code: 'UPSTREAM' })).mockResolvedValueOnce(summary())
    await mountView()
    expect(wrapper.find('[role="alert"]').text()).toContain('서버가 응답하지 않습니다.')
    await wrapper.findAll('button').find((b) => b.text().includes('다시 시도')).trigger('click')
    await flushPromises()
    expect(has('외부 API 상태')).toBe(true)
  })

  it('호출 기록이 하나도 없으면 안내하고, 모든 API 를 DATA 부족으로 표시한다 (정상이라고 하지 않는다)', async () => {
    const empty = summary({
      overall: 'insufficient', totals: { requests: 0, failures: 0 },
      apis: ['tvmaze', 'sunrise-sunset', 'open-meteo', 'photon'].map((s) => apiRow(s, { state: 'insufficient', reasons: ['표본 0건 < 최소 5건 — 상태를 판단하지 않습니다'], requests: 0, success: 0, success_rate: null, failure_rate: null, avg_ms: null, p95_ms: null, status_codes: {}, last_success_at: null, series: [hour(10), hour(11)] })),
      hourly: [hour(10), hour(11)],
    })
    api.getMonitorSummary.mockResolvedValue(empty)
    await mountView()
    expect(has('기록된 외부 API 호출이 없습니다')).toBe(true)
    expect(wrapper.findAll('.badge').filter((b) => b.text().includes('DATA 부족'))).toHaveLength(5) // 전체 1 + API 4
    expect(has('HEALTHY')).toBe(false)
    expect(has('이 기간의 호출 기록 없음')).toBe(true)
  })
})

describe('API 카드와 판정 표시', () => {
  it('상태별 배지와 사유를 서버가 준 값 그대로 보여 준다', async () => {
    api.getMonitorSummary.mockResolvedValue(
      summary({
        overall: 'critical',
        apis: [
          apiRow('tvmaze'),
          apiRow('sunrise-sunset', { state: 'degraded', reasons: ['p95 5000ms (기준 3000ms 이상)'], p95_ms: 5000 }),
          apiRow('open-meteo', { state: 'down', reasons: ['최근 3건 연속 사용 불가'], success_rate: 0.4, failure_rate: 0.6, unavailable: 7, status_codes: { 200: 5, 503: 7 } }),
          apiRow('photon', { state: 'insufficient', reasons: ['표본 3건 < 최소 5건 — 상태를 판단하지 않습니다'], requests: 3, p95_ms: null }),
        ],
      }),
    )
    await mountView()
    expect(card('TVMaze').text()).toContain('HEALTHY')
    expect(card('Sunrise-Sunset').text()).toContain('DEGRADED')
    expect(card('Sunrise-Sunset').text()).toContain('p95 5000ms')
    expect(card('Open-Meteo').text()).toContain('DOWN')
    expect(card('Open-Meteo').text()).toContain('503 × 7')
    expect(card('Open-Meteo').text()).toContain('40%')
    expect(wrapper.find('.mon__overall .badge').text()).toContain('CRITICAL')
  })

  it('표본이 부족한 API 는 상태를 단정하지 않고 p95 를 "표본 부족"으로 표시한다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({ apis: [apiRow('photon', { state: 'insufficient', reasons: ['표본 3건 < 최소 5건 — 상태를 판단하지 않습니다'], requests: 3, p95_ms: null })] }))
    await mountView()
    const photon = card('Photon')
    expect(photon.text()).toContain('DATA 부족')
    expect(photon.text()).toContain('표본 3건 < 최소 5건')
    expect(photon.text()).toContain('표본 부족') // p95
    expect(photon.text()).not.toContain('HEALTHY')
  })

  it('값이 없는 항목은 숫자 대신 "—"/"기록 없음"이다 (0 으로 채우지 않는다)', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({ apis: [apiRow('tvmaze', { state: 'insufficient', requests: 0, success_rate: null, failure_rate: null, avg_ms: null, p95_ms: null, last_success_at: null, status_codes: {} })] }))
    await mountView()
    const text = card('TVMaze').text()
    expect(text).toContain('—')
    expect(text).toContain('기록 없음')
  })
})

describe('이상 징후', () => {
  it('감지된 이상 징후를 심각도와 함께 보여 준다', async () => {
    api.getMonitorSummary.mockResolvedValue(
      summary({ overall: 'warning', anomalies: [{ rule: 'slow_response', severity: 'warn', source: 'photon', message: 'photon 응답이 느립니다 (p95 4000ms)', evidence: {} }, { rule: 'repeated_failures', severity: 'critical', source: 'tvmaze', message: 'tvmaze 요청이 3회 연속 실패했습니다', evidence: {} }] }),
    )
    await mountView()
    const list = wrapper.find('.mon__anoms')
    expect(list.text()).toContain('photon 응답이 느립니다')
    expect(list.text()).toContain('WARN')
    expect(list.text()).toContain('CRITICAL')
  })

  it('이상이 없으면 "판정 가능한 규칙에서"라고 한정해서 말한다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary())
    await mountView()
    expect(has('판정 가능한 규칙에서 이상 징후가 없습니다')).toBe(true)
  })

  it('근거가 없는 F3020 규칙은 "이상 없음"이 아니라 "판정 불가"로 표시한다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary())
    await mountView()
    const na = card('판정 불가')
    expect(na.text()).toContain('재계획 과다')
    expect(na.text()).toContain('계획에 없던 Tool 호출')
    expect(na.text()).toContain('판정할 수 없습니다')
    expect(na.text()).toContain('LLM 미연결')
  })
})

describe('최근 오류 · 로그 보관', () => {
  it('최근 오류를 표로 보여 주고, 없으면 안내한다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({ recent_errors: [{ ts: '2026-11-20T12:00:00.000+00:00', source: 'photon', status: 503, category: 'unavailable', duration_ms: 1200, message: 'GET /api/ -> 503' }] }))
    await mountView()
    const row = wrapper.find('.mon__errs tbody tr').text()
    expect(row).toContain('photon')
    expect(row).toContain('503')
    expect(row).toContain('사용 불가')
    expect(row).toContain('1200ms')
    wrapper.unmount()
    api.getMonitorSummary.mockResolvedValue(summary())
    await mountView()
    expect(has('이 기간에 실패한 호출이 없습니다')).toBe(true)
  })

  it('로그 보관 현황을 건수와 정책으로 보여 주고, Raid 는 정리 대상이 아님을 알린다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({ retention: { max_age_days: 30, max_events: 50000, events: 25000, oldest_at: null, newest_at: null, last_prune: { at: '2026-11-20T12:00:00.000+00:00', deleted_by_age: 5, deleted_by_count: 2 } } }))
    await mountView()
    const meter = wrapper.find('[role="meter"]')
    expect(meter.attributes('aria-valuenow')).toBe('25000')
    expect(meter.attributes('aria-valuemax')).toBe('50000')
    expect(meter.find('span').attributes('style')).toContain('width: 50%')
    expect(has('25,000 / 50,000건')).toBe(true)
    expect(has('기간 5건, 건수 2건 삭제')).toBe(true)
    expect(has('Raid 데이터는 정리 대상이 아닙니다')).toBe(true)
  })
})

describe('기간 선택과 갱신', () => {
  it('기간 버튼을 누르면 그 기간으로 다시 조회한다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary())
    await mountView()
    expect(api.getMonitorSummary.mock.calls[0][0]).toBe(24)
    await wrapper.findAll('.mon__win').find((b) => b.text() === '7일').trigger('click')
    await flushPromises()
    expect(api.getMonitorSummary.mock.calls.at(-1)[0]).toBe(168)
    expect(wrapper.findAll('.mon__win').find((b) => b.text() === '7일').attributes('aria-pressed')).toBe('true')
  })

  it('갱신에 실패해도 이전 집계는 남기고 오래된 값임을 알린다', async () => {
    api.getMonitorSummary.mockResolvedValueOnce(summary()).mockRejectedValueOnce(Object.assign(new Error('서버가 응답하지 않습니다.'), { code: 'UPSTREAM' }))
    await mountView()
    await wrapper.findAll('button').find((b) => b.text().includes('새로고침')).trigger('click')
    await flushPromises()
    expect(has('외부 API 상태')).toBe(true)
    expect(wrapper.find('.mon__stale').text()).toContain('마지막으로 받은 집계')
  })

  it('자동 새로고침은 30초마다 다시 조회하고, 끄면 멈추며, 화면이 사라지면 정리된다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary())
    await mountView()
    expect(api.getMonitorSummary).toHaveBeenCalledTimes(1)
    vi.advanceTimersByTime(30_000)
    await flushPromises()
    expect(api.getMonitorSummary).toHaveBeenCalledTimes(2)

    await wrapper.find('.mon__auto input').setValue(false)
    vi.advanceTimersByTime(90_000)
    await flushPromises()
    expect(api.getMonitorSummary).toHaveBeenCalledTimes(2) // 꺼져 있는 동안은 조회하지 않는다

    await wrapper.find('.mon__auto input').setValue(true)
    wrapper.unmount()
    vi.advanceTimersByTime(90_000)
    await flushPromises()
    expect(api.getMonitorSummary).toHaveBeenCalledTimes(2) // 사라진 화면은 계속 조회하지 않는다
  })

  it('오래된 응답이 늦게 도착해도 최신 기간의 결과를 덮어쓰지 않는다', async () => {
    const slow = deferred()
    api.getMonitorSummary.mockReturnValueOnce(slow.promise).mockResolvedValueOnce(summary({ totals: { requests: 99, failures: 0 } }))
    await mountView()
    await wrapper.findAll('.mon__win').find((b) => b.text() === '1시간').trigger('click')
    await flushPromises()
    slow.resolve(summary({ totals: { requests: 1, failures: 0 } })) // 옛 요청(24시간)의 응답
    await flushPromises()
    expect(wrapper.find('.mon__overall').text()).toContain('99')
  })
})

describe('Agent 실행 (F3020)', () => {
  const agent = { evaluable: true, runs: 7, by_status: { completed: 5, failed: 2 }, replans_total: 4, tool_calls_total: 31, avg_ms: 2100, p95_ms: null, guards: {}, llm: { calls: 9, failures: 1, error_codes: { TIMEOUT: 1 }, avg_ms: 900 } }

  it('Agent 실행이 없으면 "이상 없음"이 아니라 판정 불가로 안내한다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({ agent: { evaluable: false, runs: 0 } }))
    await mountView()
    expect(has('Agent 실행 없음')).toBe(true)
    expect(has('판정 불가')).toBe(true)
    expect(wrapper.find('.mon__agent').exists()).toBe(false)
  })

  it('실행 요약을 서버 집계 그대로 보여 준다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({ agent, not_evaluable: [] }))
    await mountView()
    const pairs = Object.fromEntries(wrapper.findAll('.mon__agent > div').map((d) => [d.find('dt').text(), d.find('dd').text()]))
    expect(pairs).toMatchObject({ 실행: '7', 완료: '5', 실패: '2', '재계획 합계': '4', 'Tool 호출': '31', '평균 소요': '2100ms', 'LLM 호출 · 실패': '9 · 1' })
  })

  it('이상 징후에는 장애 출처(외부 API · Agent · LLM)를 함께 보여 준다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({
      agent, not_evaluable: [],
      anomalies: [
        { rule: 'slow_response', severity: 'warn', origin: 'external_api', source: 'tvmaze', message: 'tvmaze 응답이 느립니다' },
        { rule: 'unplanned_tool_call', severity: 'critical', origin: 'agent', source: 'agent', message: '계획에 없던 Tool 호출이 1번 차단되었습니다' },
        { rule: 'llm_failures', severity: 'warn', origin: 'llm', source: 'gms', message: 'LLM 호출 20%가 실패했습니다' },
      ],
    }))
    await mountView()
    expect(wrapper.findAll('.mon__origin').map((o) => o.text())).toEqual(['외부 API', 'Agent', 'LLM'])
  })
})

describe('원인 진단 (F3020)', () => {
  const base = { evaluable: true, runs: 2, by_status: { completed: 2 }, replans_total: 3, tool_calls_total: 9, avg_ms: 3000, p95_ms: null, guards: {}, llm: { calls: 3, failures: 0, error_codes: {}, avg_ms: 800 } }

  it('진단은 경고와 별도 패널로 보이고 규칙 판정과 별개라고 밝힌다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({
      not_evaluable: [], agent: { ...base, diagnoses: [{ ts: '2026-11-20T12:00:00Z', run_id: 'run-1', rules: ['repeated_tool_call'], status: 'ok', text: '검색이 반복되었습니다.', error_code: null }] },
      anomalies: [{ rule: 'repeated_tool_call', severity: 'warn', origin: 'agent', source: 'agent', message: '같은 Tool 반복' }],
    }))
    await mountView()
    expect(card('원인 진단').text()).toContain('검색이 반복되었습니다.')
    expect(card('원인 진단').text()).toContain('경고 수에는 포함되지 않습니다')
    expect(wrapper.find('.mon__anoms').text()).not.toContain('검색이 반복되었습니다.')
  })

  it('진단이 실패한 기록은 실패 사유 코드로 보인다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({
      not_evaluable: [], agent: { ...base, diagnoses: [{ ts: '2026-11-20T12:00:00Z', run_id: 'run-1', rules: ['excessive_replanning'], status: 'failed', text: null, error_code: 'TIMEOUT' }] },
    }))
    await mountView()
    expect(card('원인 진단').text()).toContain('진단 실패 (TIMEOUT)')
  })

  it('진단 기록이 없으면 패널을 만들지 않는다', async () => {
    api.getMonitorSummary.mockResolvedValue(summary({ not_evaluable: [], agent: { ...base, diagnoses: [] } }))
    await mountView()
    expect(card('원인 진단')).toBeUndefined()
  })
})
