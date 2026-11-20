import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { deferred, makeRouter, sampleRaid } from '../helpers.js'

const store = vi.hoisted(() => ({ listRaids: vi.fn(), deleteRaid: vi.fn(), getRaid: vi.fn() }))
vi.mock('../../src/services/raidStoreApi.js', () => store)
vi.mock('../../src/services/intelApi.js', () => ({ getShow: vi.fn(), getEpisodes: vi.fn() }))

import RaidsView from '../../src/views/RaidsView.vue'

let wrapper
async function open() {
  const router = makeRouter()
  router.push('/raids')
  await router.isReady()
  wrapper = mount(RaidsView, { global: { plugins: [router] } })
  await flushPromises()
  return router
}
const cards = () => wrapper.findAll('.raid')
const button = (text) => wrapper.findAll('button').find((b) => b.text().includes(text))

beforeEach(() => {
  store.listRaids.mockReset()
  store.deleteRaid.mockReset()
})
afterEach(() => wrapper?.unmount())

describe('Raids 화면 상태', () => {
  it('불러오는 동안 로딩을 보여 준다', async () => {
    store.listRaids.mockReturnValue(deferred().promise)
    await open()
    expect(wrapper.text()).toContain('Raid 목록 불러오는 중')
    expect(cards()).toHaveLength(0)
  })

  it('저장된 Raid 가 없으면 빈 상태와 첫 Raid 버튼을 보여 준다', async () => {
    store.listRaids.mockResolvedValue([])
    await open()
    expect(wrapper.text()).toContain('저장된 Raid가 없습니다')
    expect(button('첫 Raid 만들기')).toBeTruthy()
  })

  it('오류가 나면 안전한 문장과 다시 시도를 보여 주고, 다시 시도하면 복구된다', async () => {
    store.listRaids.mockRejectedValueOnce(Object.assign(new Error('서버가 응답하지 않습니다. 잠시 후 다시 시도해 주세요.'), { code: 'UPSTREAM' }))
    store.listRaids.mockResolvedValueOnce([sampleRaid(1)])
    await open()
    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('서버가 응답하지 않습니다')
    await button('다시 시도').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(cards()).toHaveLength(1)
  })

  it('Raid 카드에 판정과 겹침을 표시하고, 음수 여유는 초과로 보여 준다', async () => {
    store.listRaids.mockResolvedValue([
      sampleRaid(1, { overlap_ids: [2] }),
      sampleRaid(2, { title: '넘치는 Raid', overlap_ids: [1], analysis: { ...sampleRaid().analysis, verdict: 'FAILED', buffer_min: -59 } }),
    ])
    await open()
    expect(cards()).toHaveLength(2)
    expect(cards()[0].text()).toContain('RAID CLEARED')
    expect(cards()[0].text()).toContain('겹침 1건')
    expect(cards()[0].text()).toContain('다음 Raid와 시간이 겹칩니다: #2')
    expect(cards()[1].text()).toContain('SUNRISE BREACH')
    expect(cards()[1].text()).toContain('−59분')
  })

  it('분석·수정 링크는 해당 Raid 로 이동한다', async () => {
    store.listRaids.mockResolvedValue([sampleRaid(7)])
    await open()
    const hrefs = wrapper.findAll('a').map((a) => a.attributes('href'))
    expect(hrefs).toContain('/analysis?raid=7')
    expect(hrefs).toContain('/setup?raid=7')
  })
})

describe('삭제 (2단계 확인)', () => {
  beforeEach(() => {
    store.listRaids.mockResolvedValueOnce([sampleRaid(1), sampleRaid(2, { title: '두번째' })])
  })

  it('첫 클릭은 확인만 요청하고 지우지 않으며, 취소하면 원래대로 돌아간다', async () => {
    await open()
    await wrapper.find('button[aria-label="Raid 1 삭제"]').trigger('click')
    expect(button('정말 삭제')).toBeTruthy()
    expect(store.deleteRaid).not.toHaveBeenCalled()
    await button('취소').trigger('click')
    expect(button('정말 삭제')).toBeFalsy()
    expect(store.deleteRaid).not.toHaveBeenCalled()
    expect(cards()).toHaveLength(2)
  })

  it('확인하면 삭제하고 목록을 다시 받는다 (겹침 표시가 바뀔 수 있어서)', async () => {
    await open()
    store.deleteRaid.mockResolvedValue(null)
    store.listRaids.mockResolvedValueOnce([sampleRaid(2, { title: '두번째' })])
    await wrapper.find('button[aria-label="Raid 1 삭제"]').trigger('click')
    await button('정말 삭제').trigger('click')
    await flushPromises()
    expect(store.deleteRaid).toHaveBeenCalledWith(1)
    expect(store.listRaids).toHaveBeenCalledTimes(2)
    expect(cards()).toHaveLength(1)
    expect(wrapper.text()).toContain('두번째')
  })

  it('삭제에 실패하면 오류를 보여 주고 카드는 그대로 둔다', async () => {
    await open()
    store.deleteRaid.mockRejectedValue(Object.assign(new Error('그 Raid 를 찾지 못했습니다.'), { code: 'NOT_FOUND' }))
    await wrapper.find('button[aria-label="Raid 1 삭제"]').trigger('click')
    await button('정말 삭제').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('그 Raid 를 찾지 못했습니다.')
    expect(cards()).toHaveLength(2)
  })
})
