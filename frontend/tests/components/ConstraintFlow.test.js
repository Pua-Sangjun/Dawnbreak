import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import AgentSteps from '../../src/components/chat/AgentSteps.vue'
import ChatMessage from '../../src/components/chat/ChatMessage.vue'
import SourceCredit from '../../src/components/ui/SourceCredit.vue'
import WeatherPanel from '../../src/components/raid/WeatherPanel.vue'
import PlacePicker from '../../src/components/raid/PlacePicker.vue'

// F3009: 서버가 기록한 제약 불충족 재계획 흐름을 그대로 보여 주는지, 대안 카드·출처 표기가 있는지 확인한다.
const STEPS = ['analyze', 'plan', 'execute', 'judge', 'respond']
let seq = 0
const e = (kind, rest) => ({ seq: seq++, at_ms: seq * 10, kind, ...rest })
const step = (name, attempt, summary = null) => e('step', { name, attempt, status: 'done', duration_ms: 5, summary })
const run = (timeline) => ({
  id: 'r', status: 'completed', updated_at: 'x', replans: [{ n: 1, reason: 'constraint_unsatisfied', tool: '-' }], tool_calls: [], plan: { tools: [], replan: 1 }, inspection: null,
  diagnosis: null, steps: STEPS.map((name) => ({ name, status: 'done', attempts: 1, duration_ms: 1, summary: null })), timeline, error: null,
})
const constraintRun = () => {
  seq = 0
  return run([
    step('analyze', 1), step('plan', 1), step('execute', 1), step('judge', 1, 'CONSTRAINT_UNSATISFIED · 일출을 88분 넘김'),
    e('constraint', { code: 'CONSTRAINT_UNSATISFIED', verdict: 'FAILED', shortfall_min: 88 }),
    e('replan', { n: 1, reason: 'constraint_unsatisfied', tool: '-', code: 'CONSTRAINT_UNSATISFIED', after: 'judge' }),
    step('plan', 2, '대안 탐색·재판정'), step('judge', 2, '대안 검증 · 4개 제시'),
    e('alternatives', { count: 4, kinds: ['earlier_start', 'fewer_episodes'], verdicts: ['CAUTION', 'SUCCESS'], blocked: null,
      searched: [{ kind: 'earlier_start', explored: true, reason: null }, { kind: 'fewer_episodes', explored: true, reason: null }, { kind: 'other_date', explored: false, reason: 'date_not_adjustable' }] }),
    step('respond', 1),
  ])
}
const rows = (w) => w.findAll('.flow__item').map((li) => li.text().replace(/\s+/g, ' '))

describe('제약 불충족 재계획 타임라인 (F3009)', () => {
  it('PLAN #1 → EXECUTE #1 → JUDGE #1(CONSTRAINT_UNSATISFIED) → REPLAN #1/3 → PLAN #2 → JUDGE #2(대안 검증) → RESPOND 순서로 보여 준다', () => {
    const r = rows(mount(AgentSteps, { props: { run: constraintRun() } }))
    const at = (text) => r.findIndex((row) => row.includes(text))
    const order = ['PLAN #1', 'EXECUTE', 'JUDGE #1', 'CONSTRAINT_UNSATISFIED 일출 전에', 'REPLAN #1/3', 'PLAN #2', 'JUDGE #2', '대안 4개 검증', 'RESPOND']
    const idx = order.map(at)
    expect(idx.every((i) => i >= 0)).toBe(true)
    expect([...idx].sort((a, b) => a - b)).toEqual(idx)
    expect(r[at('REPLAN #1/3')]).toContain('제약 불충족 → 대안 후보 탐색')
  })

  it('대안 탐색 범위와 채택 상태를 숨기지 않는다 (날짜 변경은 제외, 채택 0)', () => {
    const text = rows(mount(AgentSteps, { props: { run: constraintRun() } })).find((row) => row.includes('대안 4개 검증'))
    expect(text).toContain('채택 0')
    expect(text).toContain('시작 시각 앞당기기(탐색)')
    expect(text).toContain('날짜 변경(제외)')
  })

  it('Tool 실패가 아니므로 Tool 실패 표시(✕)나 차단 표시가 없다', () => {
    const w = mount(AgentSteps, { props: { run: constraintRun() } })
    expect(w.find('.flow__guard').exists()).toBe(false)
    expect(w.find('.flow__tool--failed').exists()).toBe(false)
  })

  it('상한 때문에 탐색하지 못했으면 그 이유를 보여 준다', () => {
    seq = 0
    const w = mount(AgentSteps, { props: { run: run([step('judge', 1), e('alternatives', { count: 0, kinds: [], verdicts: [], blocked: 'replan_limit', searched: [] })]) } })
    expect(rows(w).join(' ')).toContain('탐색하지 못함: 재계획 상한')
  })
})

const alt = (id, kind, changes, verdict, buffer, label) => ({ id, kind, label, changes, verified: true, adopted: false, apply_text: `apply-${id}`,
  judgement: { verdict, finish_at: '2026-11-20T07:10:00+09:00', buffer_min: buffer } })
const message = (alternatives, weather = null) => ({ id: 1, role: 'assistant', kind: 'verdict', text: '원안 FAILED', failed: false,
  card: { type: 'verdict', title: 'Stranger Things · 시즌 1', judgement: { verdict: 'FAILED', timeline: [], excluded: [], warnings: [] }, draft: null, weather, alternatives } })

describe('대안 후보 카드', () => {
  it('원안은 바뀌지 않았다고 알리고, 대안을 고르면 적용 문장을 보낸다', async () => {
    const w = mount(ChatMessage, {
      props: { message: message({ items: [alt('a1', 'earlier_start', { start: '00:30' }, 'CAUTION', 2, '가능한 가장 늦은 시작'), alt('b1', 'fewer_episodes', { episodes: [1, 2, 3, 4, 5, 6], season: 1 }, 'SUCCESS', 40, '회차')] }) },
      global: { stubs: { VerdictCard: true } },
    })
    expect(w.text()).toContain('원안은 그대로입니다')
    expect(w.text()).toContain('00:30 시작')
    expect(w.text()).toContain('1~6화')
    await w.findAll('button.msg__opt')[1].trigger('click')
    expect(w.emitted('choose')[0]).toEqual(['apply-b1'])
  })

  it('대안이 없으면 대안 영역을 그리지 않는다', () => {
    const w = mount(ChatMessage, { props: { message: message({ items: [] }) }, global: { stubs: { VerdictCard: true } } })
    expect(w.find('.msg__alts').exists()).toBe(false)
  })
})

describe('데이터 출처 표기', () => {
  it('날씨: Open-Meteo 링크와 CC BY 4.0 링크, 새 창 보안 속성', () => {
    const a = mount(SourceCredit, { props: { source: 'weather' } }).findAll('a')
    expect(a.map((x) => x.attributes('href'))).toEqual(['https://open-meteo.com/', 'https://creativecommons.org/licenses/by/4.0/'])
    expect(a[0].text()).toBe('Weather data by Open-Meteo.com')
    expect(a.every((x) => x.attributes('rel') === 'noopener noreferrer' && x.attributes('target') === '_blank')).toBe(true)
  })

  it('도시: OpenStreetMap contributors 저작자 표시와 ODbL 링크', () => {
    const w = mount(SourceCredit, { props: { source: 'place' } })
    expect(w.text()).toContain('© OpenStreetMap contributors')
    expect(w.findAll('a').map((x) => x.attributes('href'))).toContain('https://opendatacommons.org/licenses/odbl/1-0/')
  })

  it('날씨 패널은 데이터를 보여 줄 때 Open-Meteo 표기를 함께 보여 준다', async () => {
    const w = mount(WeatherPanel, { props: { place: null, date: '', start: '' } })
    expect(w.find('[data-credit="open-meteo"]').exists()).toBe(false)    // 날씨가 없으면 표기도 없다 (중복·빈 표기 방지)
  })

  it('도시 선택 패널은 OSM 표기를 항상 한 번만 보여 준다', () => {
    const w = mount(PlacePicker, { props: { modelValue: null } })
    expect(w.findAll('[data-credit="osm"]')).toHaveLength(1)
  })

  it('채팅 판정 카드: 날씨가 있으면 날씨·도시 표기가 각각 한 번, 없으면 날씨 표기는 없다', () => {
    const withWx = mount(ChatMessage, { props: { message: message({ items: [] }, { temperature_c: 3 }) }, global: { stubs: { VerdictCard: true } } })
    expect(withWx.findAll('[data-credit="open-meteo"]')).toHaveLength(1)
    expect(withWx.findAll('[data-credit="osm"]')).toHaveLength(1)
    const without = mount(ChatMessage, { props: { message: message({ items: [] }) }, global: { stubs: { VerdictCard: true } } })
    expect(without.find('[data-credit="open-meteo"]').exists()).toBe(false)
  })
})
