import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

import VerdictCard from '../../src/components/raid/VerdictCard.vue'
import EpisodePicker from '../../src/components/raid/EpisodePicker.vue'

const place = { resolved_name: 'Seoul', tz: 'Asia/Seoul', lat: 37.57, lon: 126.98 }
const result = (over = {}) => ({
  verdict: 'SUCCESS', place, start_at: '2026-11-20T23:00:00+09:00', finish_at: '2026-11-21T01:37:00+09:00', sunrise_at: '2026-11-21T07:17:38+09:00',
  latest_start_at: '2026-11-21T04:40:38+09:00', safe_start_at: '2026-11-21T04:10:38+09:00', total_runtime_min: 157, episode_count: 3,
  time_to_sunrise_min: 497, buffer_min: 340, caution_min: 30, excluded: [], warnings: [], timeline: [], ...over,
})

let wrapper
afterEach(() => wrapper?.unmount())

describe('VerdictCard 상태', () => {
  beforeEach(() => vi.useFakeTimers({ now: new Date('2026-11-20T00:00:00Z') }))
  afterEach(() => vi.useRealTimers())
  const mountCard = (props) => (wrapper = mount(VerdictCard, { props }))

  it('결과가 없으면 판정 대기 안내를 보여 준다', () => {
    mountCard({ result: null })
    expect(wrapper.text()).toContain('판정 대기')
  })

  it('처음 계산하는 동안은 로딩, 재계산 중에는 이전 결과를 흐리게 두고 표시한다', () => {
    mountCard({ result: null, loading: true })
    expect(wrapper.text()).toContain('계산 중')
    wrapper.unmount()
    mountCard({ result: result(), loading: true })
    expect(wrapper.text()).toContain('재계산 중')
    expect(wrapper.text()).toContain('RAID CLEARED')
    expect(wrapper.classes()).toContain('vc--busy')
  })

  it('오류는 서버가 준 사용자용 문장만 보여 준다', () => {
    mountCard({ result: null, error: { message: '그 도시를 찾지 못했습니다.' } })
    expect(wrapper.find('[role="alert"]').text()).toContain('그 도시를 찾지 못했습니다.')
    expect(wrapper.text()).toContain('판정하지 못했습니다')
  })

  it.each([
    ['SUCCESS', 'RAID CLEARED', '일출 전에 Raid Cleared 가능'],
    ['CAUTION', 'CAUTION', '여유가 30분 미만'],
    ['FAILED', 'SUNRISE BREACH', 'Sunrise Breach'],
  ])('%s 판정은 %s 배지와 문구를 보여 준다', (verdict, badge, headline) => {
    mountCard({ result: result({ verdict, buffer_min: verdict === 'FAILED' ? -45 : 20 }) })
    expect(wrapper.find('.badge').text()).toContain(badge)
    expect(wrapper.find('.vc__headline').text()).toContain(headline)
  })

  it('시작 시각이 없으면 판정 대신 시작 가능 최종 시각을 알려 준다', () => {
    mountCard({ result: result({ verdict: null, start_at: null, finish_at: null, buffer_min: null, time_to_sunrise_min: null }) })
    expect(wrapper.find('.badge').text()).toContain('STANDBY')
    expect(wrapper.find('.vc__headline').text()).toContain('시작 시각을 정하면 판정합니다')
    expect(wrapper.text()).toContain('11월 21일 04:40')
  })

  it('시간은 도시의 시간대로 표시한다 (브라우저 시간대가 아니다)', () => {
    mountCard({ result: result() })
    expect(wrapper.text()).toContain('11월 21일 01:37') // 서울 KST 기준
    wrapper.unmount()
    mountCard({ result: result({ finish_at: '2026-11-21T01:37:00+09:00', place: { ...place, tz: 'America/New_York' } }) })
    expect(wrapper.text()).toContain('11월 20일 11:37') // 같은 순간을 뉴욕(EST)으로
  })

  it('미래의 일출은 카운트다운을, 이미 지난 일출은 안내 문구를 보여 준다', () => {
    mountCard({ result: result() })
    expect(wrapper.text()).toContain('SUNRISE T-MINUS')
    wrapper.unmount()
    mountCard({ result: result({ sunrise_at: '2026-11-19T07:17:38+09:00' }) })
    expect(wrapper.text()).toContain('이미 지났습니다')
    expect(wrapper.text()).not.toContain('SUNRISE T-MINUS')
  })

  it('경고와 제외된 에피소드를 안내한다', () => {
    mountCard({ result: result({ warnings: ['DAYTIME_START', 'START_AMBIGUOUS', 'EPISODES_EXCLUDED'], excluded: [{ number: 2 }, { number: 3 }] }) })
    const text = wrapper.find('.vc__notes').text()
    expect(text).toContain('낮에 시작')
    expect(text).toContain('두 번 옵니다')
    expect(text).toContain('2편은 계산에서 제외')
  })
})

describe('EpisodePicker', () => {
  const eps = [
    { season: 1, number: 1, name: 'Pilot', runtime: 49 },
    { season: 1, number: 2, name: 'Special', runtime: null },
    { season: 1, number: 3, name: 'Third', runtime: 52 },
  ]
  const mountPicker = (props) => (wrapper = mount(EpisodePicker, { props }))

  it('러닝타임이 없는 회차는 미확인으로 표시하고 고를 수 없다', () => {
    mountPicker({ episodes: eps, selectable: true, selected: {} })
    const boxes = wrapper.findAll('input[type="checkbox"]')
    expect(boxes.map((b) => b.element.disabled)).toEqual([false, true, false])
    expect(wrapper.text()).toContain('러닝타임 미확인')
    expect(wrapper.text()).toContain('러닝타임을 알 수 없는 1편은 고를 수 없습니다')
  })

  it('체크하면 toggle 이벤트로 해당 에피소드를 올린다', async () => {
    mountPicker({ episodes: eps, selectable: true, selected: {} })
    await wrapper.findAll('input[type="checkbox"]')[0].setValue(true)
    expect(wrapper.emitted('toggle')[0][0]).toMatchObject({ number: 1, runtime: 49 })
  })

  it('전체 선택 버튼은 선택 상태에 따라 선택/해제로 바뀐다', async () => {
    mountPicker({ episodes: eps, selectable: true, selected: {} })
    expect(wrapper.find('button').text()).toBe('시즌 전체 선택')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('select-all')).toHaveLength(1)
    wrapper.unmount()
    mountPicker({ episodes: eps, selectable: true, selected: { '1:1': eps[0], '1:3': eps[2] } }) // 고를 수 있는 회차를 모두 고른 상태
    expect(wrapper.find('button').text()).toBe('시즌 선택 해제')
    await wrapper.find('button').trigger('click')
    expect(wrapper.emitted('clear')).toHaveLength(1)
  })

  it('읽기 전용(Intel)에서는 체크박스가 없다', () => {
    mountPicker({ episodes: eps })
    expect(wrapper.findAll('input')).toHaveLength(0)
    expect(wrapper.text()).toContain('49분')
  })
})
