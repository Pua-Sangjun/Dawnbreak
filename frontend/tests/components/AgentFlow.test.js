import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import AgentSteps from '../../src/components/chat/AgentSteps.vue'

// 서버가 기록한 타임라인(run.timeline)을 그대로 표시하는지 확인한다. 값은 모두 실제 응답과 같은 모양이다.
const STEPS = ['analyze', 'plan', 'execute', 'judge', 'respond']
const run = (over = {}) => ({
  id: 'run-1', status: 'completed', updated_at: 'x', replans: [], tool_calls: [], plan: { tools: [], replan: 0 }, inspection: null, diagnosis: null,
  steps: STEPS.map((name) => ({ name, status: 'done', attempts: 1, duration_ms: 10, summary: null })), timeline: [], error: null, ...over,
})
let seq = 0
const e = (kind, rest) => ({ seq: seq++, at_ms: seq * 10, kind, ...rest })
const step = (name, attempt, status, extra = {}) => e('step', { name, attempt, status, duration_ms: 12, summary: null, ...extra })
const tool = (name, status, code = null, stepName = 'execute') => e('tool', { tool: name, status, ok: status === 'ok', code, duration_ms: 30, reused: status === 'reused', step: stepName })
const replan = (n, reason, toolName, code, after = 'execute') => e('replan', { n, reason, tool: toolName, code, after })
const flowText = (w) => w.find('.flow').text().replace(/\s+/g, ' ')

// PLAN #1 → EXECUTE #1(search 실패) → REPLAN #1 → PLAN #2 → EXECUTE #2(성공) → JUDGE → RESPOND
const recovered = () => {
  seq = 0
  return run({
    replans: [{ n: 1, reason: 'upstream_error', tool: 'search_candidates' }],
    timeline: [
      step('analyze', 1, 'done'), step('plan', 1, 'done'), step('execute', 1, 'failed'),
      tool('search_candidates', 'failed', 'UPSTREAM'),
      replan(1, 'upstream_error', 'search_candidates', 'UPSTREAM'),
      step('plan', 2, 'done'), step('execute', 2, 'done'), tool('search_candidates', 'ok'), tool('get_show_details', 'ok'),
      step('judge', 1, 'done'), tool('get_dawn', 'ok', null, 'judge'), step('respond', 1, 'done'),
    ],
  })
}

describe('재계획 지점 표시 (F3019)', () => {
  it('재계획이 있었던 실행은 서버가 기록한 순서 그대로 단계·Tool·재계획을 펼쳐 보여 준다', () => {
    const w = mount(AgentSteps, { props: { run: recovered() } })
    const rows = w.findAll('.flow__item').map((li) => li.text().replace(/\s+/g, ' '))
    expect(rows[0]).toContain('ANALYZE')
    expect(rows.findIndex((r) => r.includes('PLAN #1'))).toBeLessThan(rows.findIndex((r) => r.includes('EXECUTE #1')))
    const iFail = rows.findIndex((r) => r.startsWith('✕ search_candidates') || r.includes('search_candidates 실패'))
    const iReplan = rows.findIndex((r) => r.includes('REPLAN #1/3'))
    const iPlan2 = rows.findIndex((r) => r.includes('PLAN #2'))
    expect(iFail).toBeGreaterThan(rows.findIndex((r) => r.includes('EXECUTE #1')))
    expect(iReplan).toBeGreaterThan(iFail)        // 실패한 호출 바로 뒤에 재계획이 온다
    expect(iPlan2).toBeGreaterThan(iReplan)       // 그다음에 다시 계획한다
    expect(rows.at(-1)).toContain('RESPOND')
  })

  it('재계획 줄에는 원인 Tool·실패 유형·번호·직전 단계가 있다', () => {
    const w = mount(AgentSteps, { props: { run: recovered() } })
    const text = w.find('.flow__replan').text().replace(/\s+/g, ' ')
    expect(text).toContain('REPLAN #1/3')
    expect(text).toContain('외부 서비스 오류')
    expect(text).toContain('search_candidates')
    expect(text).toContain('UPSTREAM')
    expect(text).toContain('EXECUTE 뒤')
    expect(text).toContain('search_candidates UPSTREAM')   // Tool 이름과 실패 코드 사이가 붙지 않는다
    expect(text).toContain('외부 서비스 오류 · search_candidates UPSTREAM · EXECUTE 뒤')
  })

  it('다시 계획된 단계에만 시도 번호가 붙고, 한 번만 한 단계에는 붙지 않는다', () => {
    const w = mount(AgentSteps, { props: { run: recovered() } })
    const steps = w.findAll('.flow__step strong').map((s) => s.text())
    expect(steps).toEqual(['ANALYZE', 'PLAN #1', 'EXECUTE #1', 'PLAN #2', 'EXECUTE #2', 'JUDGE', 'RESPOND'])
  })

  it('표시하는 재계획·Tool 개수가 서버 기록과 정확히 같다 (없는 재계획을 만들지 않는다)', () => {
    const r = recovered()
    const w = mount(AgentSteps, { props: { run: r } })
    expect(w.findAll('.flow__replan')).toHaveLength(r.timeline.filter((x) => x.kind === 'replan').length)
    expect(w.findAll('.flow__tool')).toHaveLength(r.timeline.filter((x) => x.kind === 'tool').length)
    expect(w.findAll('.flow__step')).toHaveLength(r.timeline.filter((x) => x.kind === 'step').length)
  })

  it('흐름을 펼친 실행에서는 같은 내용의 별도 재계획 목록을 중복해서 보이지 않는다', () => {
    const w = mount(AgentSteps, { props: { run: recovered() } })
    expect(w.find('section[aria-label="재계획"]').exists()).toBe(false)
  })

  it('취소로 중단된 실행의 열려 있던 Tool 은 "호출 중"이 아니라 "중단됨"으로 보이고 현재 작업 표시도 없다', () => {
    seq = 0
    const cancelled = run({ status: 'cancelled', error: { code: 'CANCELLED', message: '...' }, replans: [{ n: 1, reason: 'upstream_error', tool: 'search_candidates' }],
      timeline: [step('execute', 1, 'failed'), replan(1, 'upstream_error', 'search_candidates', 'UPSTREAM'), step('plan', 2, 'done'), step('execute', 2, 'interrupted'), tool('search_places', 'interrupted')] })
    const w = mount(AgentSteps, { props: { run: cancelled } })
    expect(w.find('.flow__tool').text()).toContain('중단됨')
    expect(w.text()).not.toContain('호출 중')
    expect(w.find('.steps__now').exists()).toBe(false)
    expect(w.find('.flow__end').text()).toContain('취소되었습니다')
  })

  it('재계획이 없는 정상 실행에는 흐름 표시 없이 기존 단계 목록만 보인다', () => {
    seq = 0
    const normal = run({ timeline: [step('analyze', 1, 'done'), step('plan', 1, 'done'), step('execute', 1, 'done'), tool('search_candidates', 'ok'), step('judge', 1, 'done'), step('respond', 1, 'done')] })
    const w = mount(AgentSteps, { props: { run: normal } })
    expect(w.find('.flow').exists()).toBe(false)
    expect(w.find('.flow__replan').exists()).toBe(false)
    expect(w.findAll('.steps__item')).toHaveLength(5)
  })

  it('재계획 상한에 도달해 끝난 실행은 마지막에 종료 상태를 보여 준다', () => {
    seq = 0
    const limit = run({
      status: 'failed', error: { code: 'REPLAN_LIMIT', message: '...' },
      steps: STEPS.map((name, i) => ({ name, status: i < 2 ? 'done' : i === 2 ? 'failed' : 'skipped', attempts: 1, duration_ms: 1, summary: null })),
      replans: [1, 2, 3].map((n) => ({ n, reason: 'upstream_error', tool: 'search_candidates' })),
      timeline: [
        step('analyze', 1, 'done'), step('plan', 1, 'done'), step('execute', 1, 'failed'), replan(1, 'upstream_error', 'search_candidates', 'UPSTREAM'),
        step('plan', 2, 'done'), step('execute', 2, 'failed'), replan(2, 'upstream_error', 'search_candidates', 'UPSTREAM'),
        step('plan', 3, 'done'), step('execute', 3, 'failed'), replan(3, 'upstream_error', 'search_candidates', 'UPSTREAM'),
        step('plan', 4, 'done'), step('execute', 4, 'failed'),
        e('guard', { guard: 'replan_limit', tool: 'search_candidates', step: 'execute' }), step('respond', 1, 'done'),
      ],
    })
    const w = mount(AgentSteps, { props: { run: limit } })
    expect(w.findAll('.flow__replan').map((x) => x.text().match(/#(\d)\/3/)[1])).toEqual(['1', '2', '3'])
    expect(w.find('.flow__guard').text()).toContain('재계획 상한 도달')
    expect(w.find('.flow__end').text()).toContain('재계획 상한에 도달해 종료')
    expect(w.findAll('.flow__item').some((li) => li.text().includes('JUDGE'))).toBe(false)   // 판정 단계는 실행되지 않았다
  })

  it('검증이 이상을 찾은 지점과 계획 외 호출 차단도 순서대로 보인다', () => {
    seq = 0
    const r = run({ timeline: [step('execute', 1, 'done'), e('verify', { status: 'anomaly', rules: ['repeated_tool_call'] }), e('guard', { guard: 'unplanned_tool', tool: 'search_places', step: 'execute' }), step('respond', 1, 'done')] })
    const w = mount(AgentSteps, { props: { run: r } })
    const rows = w.findAll('.flow__item').map((li) => li.text().replace(/\s+/g, ' '))
    expect(rows[1]).toContain('이상 징후')
    expect(rows[1]).toContain('같은 Tool·같은 입력 반복 호출')
    expect(rows[2]).toContain('계획에 없던 Tool 호출을 차단')
  })

  it('접근 가능한 이름이 있는 목록이고 상태가 글자로도 표시된다 (색에만 의존하지 않는다)', () => {
    const w = mount(AgentSteps, { props: { run: recovered() } })
    expect(w.find('ol.flow').attributes('aria-label')).toContain('실행 흐름')
    expect(flowText(w)).toContain('실패')
    expect(flowText(w)).toContain('성공')
    expect(w.findAll('.flow__mark').every((m) => m.attributes('aria-hidden') === 'true')).toBe(true)
  })

  it('timeline 이 없는 이전 형식의 응답도 기존 표시로 동작한다 (호환)', () => {
    const legacy = run({ replans: [{ n: 1, reason: 'upstream_error', tool: 'search_candidates' }] })
    delete legacy.timeline
    const w = mount(AgentSteps, { props: { run: legacy } })
    expect(w.find('.flow').exists()).toBe(false)
    expect(w.findAll('.steps__item')).toHaveLength(5)
    expect(w.text()).toContain('재계획 1/3')
  })
})

describe('긴 실행 중 현재 작업', () => {
  it('진행 중이면 서버가 기록한 호출 중인 Tool 을 지금 하는 일로 보여 준다', () => {
    seq = 0
    const running = run({ status: 'running', timeline: [step('analyze', 1, 'done'), step('plan', 1, 'done'), step('execute', 1, 'running'), tool('search_candidates', 'ok'), tool('search_places', 'running'), tool('get_show_details', 'running')] })
    const w = mount(AgentSteps, { props: { run: running } })
    expect(w.find('.steps__now').text()).toContain('search_places, get_show_details 호출 중')
    expect(w.find('.steps__now').attributes('role')).toBe('status')
  })

  it('이미 끝난 실행에 오래된 running 항목이 남아 있어도(이전 형식) 현재 작업으로 보여 주지 않는다', () => {
    seq = 0
    const stale = run({ status: 'completed', timeline: [step('execute', 1, 'done'), tool('search_places', 'running')] })
    expect(mount(AgentSteps, { props: { run: stale } }).find('.steps__now').exists()).toBe(false)
  })

  it('호출 중인 Tool 이 없으면 실행 중인 단계를 보여 주고, 끝난 실행에는 표시하지 않는다', () => {
    seq = 0
    const w = mount(AgentSteps, { props: { run: run({ status: 'running', timeline: [step('analyze', 1, 'running')] }) } })
    expect(w.find('.steps__now').text()).toContain('ANALYZE 진행 중')
    expect(mount(AgentSteps, { props: { run: recovered() } }).find('.steps__now').exists()).toBe(false)
  })
})
