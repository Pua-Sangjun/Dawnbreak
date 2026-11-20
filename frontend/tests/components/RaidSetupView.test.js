import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { RouterView } from 'vue-router'
import { deferred, makeRouter, sampleRaid } from '../helpers.js'

const store = vi.hoisted(() => ({ getRaid: vi.fn(), createRaid: vi.fn(), updateRaid: vi.fn(), listRaids: vi.fn() }))
const raidApi = vi.hoisted(() => ({ judgeRaid: vi.fn(), getWeather: vi.fn() }))
vi.mock('../../src/services/raidStoreApi.js', () => store)
vi.mock('../../src/services/raidApi.js', () => raidApi)
vi.mock('../../src/services/intelApi.js', () => ({
  getShow: vi.fn().mockResolvedValue({ show_id: 2993, title: 'Stranger Things', image: null, seasons: [{ season: 1, episode_count: 8 }] }),
  getEpisodes: vi.fn().mockResolvedValue({ episodes: [] }),
}))

import RaidSetupView from '../../src/views/RaidSetupView.vue'
import { useRaidDraft } from '../../src/composables/useRaidDraft.js'

const STUBS = { ShowSearch: true, SeasonTabs: true, EpisodePicker: true, PlacePicker: true, VerdictCard: true, WeatherPanel: true }
let wrapper, router, confirmSpy
const draft = useRaidDraft()

// 화면은 RouterView 를 거쳐 렌더링해야 라우터 가드(onBeforeRouteLeave 등)가 실제 앱처럼 등록된다
const Host = defineComponent({ render: () => h(RouterView) })
async function open(path = '/setup') {
  router = makeRouter({ '/setup': RaidSetupView })
  router.push(path)
  await router.isReady()
  wrapper = mount(Host, { global: { plugins: [router], stubs: STUBS } })
  await flushPromises()
}
const button = (text) => wrapper.findAll('button').find((b) => b.text().includes(text))
const has = (text) => wrapper.text().includes(text)

beforeEach(() => {
  draft.reset()
  store.getRaid.mockReset().mockResolvedValue(sampleRaid(7, { title: '주말 정주행' }))
  store.createRaid.mockReset().mockResolvedValue(sampleRaid(8, { title: '주말 정주행', overlaps: [] }))
  store.updateRaid.mockReset().mockResolvedValue(sampleRaid(7, { title: '주말 정주행', overlaps: [] }))
  raidApi.judgeRaid.mockReset().mockResolvedValue({ verdict: 'SUCCESS' })
  raidApi.getWeather.mockReset().mockResolvedValue({})
  confirmSpy = vi.spyOn(window, 'confirm').mockReturnValue(true)
})
afterEach(() => {
  wrapper?.unmount()
  draft.reset()
})

describe('신규 모드', () => {
  it('신규 모드를 표시하고, 필요한 값이 없으면 저장 버튼이 막히며 이유를 알려 준다', async () => {
    await open()
    expect(has('새 Raid 설정')).toBe(true)
    expect(has('신규 모드')).toBe(true)
    expect(has('수정 모드')).toBe(false)
    const save = button('Raid 저장')
    expect(save.attributes('disabled')).toBeDefined()
    expect(wrapper.find('.setup__blockers').text()).toContain('에피소드를 고르세요')
    expect(wrapper.find('.setup__blockers').text()).toContain('도시를 고르세요')
  })

  it('저장하면 새 Raid 가 만들어지고, 이후 저장은 그 Raid 를 수정한다 (중복 저장 방지)', async () => {
    await open()
    draft.draft.place = { name: 'Seoul', lat: 37.57, lon: 126.98 }
    draft.toggle({ season: 1, number: 1, name: 'E1', runtime: 49 })
    draft.draft.title = '주말 정주행'
    await flushPromises()
    await button('Raid 저장').trigger('click')
    await flushPromises()
    expect(store.createRaid).toHaveBeenCalledTimes(1)
    expect(store.createRaid.mock.calls[0][0]).toMatchObject({ title: '주말 정주행', area: 'Seoul', lat: 37.57, date: draft.draft.date })
    expect(draft.mode.value).toBe('edit')
    expect(draft.draft.raidId).toBe(8)
    expect(has('저장됨')).toBe(true)
    expect(has('수정 모드')).toBe(true)
    expect(router.currentRoute.value.query.raid).toBe('8') // 새로고침하면 방금 저장한 Raid 가 열린다
    expect(store.getRaid).not.toHaveBeenCalled() // 주소만 맞추고 같은 Raid 를 다시 불러오지는 않는다
  })

  it('저장에 실패하면 오류를 보여 주고 신규 모드로 남는다', async () => {
    store.createRaid.mockRejectedValue(Object.assign(new Error('일출 정보를 가져오지 못했습니다.'), { code: 'UPSTREAM' }))
    await open()
    draft.draft.place = { name: 'Seoul', lat: 37.57, lon: 126.98 }
    draft.toggle({ season: 1, number: 1, name: 'E1', runtime: 49 })
    draft.draft.title = 't'
    await flushPromises()
    await button('Raid 저장').trigger('click')
    await flushPromises()
    expect(wrapper.find('.setup__err').text()).toContain('일출 정보를 가져오지 못했습니다.')
    expect(draft.mode.value).toBe('new')
    expect(has('저장됨')).toBe(false)
  })

  it('겹치는 Raid 가 있으면 저장은 되었다고 알리면서 겹침을 표시한다', async () => {
    store.createRaid.mockResolvedValue(sampleRaid(9, { overlaps: [{ id: 1, title: '시즌1 정주행' }] }))
    await open()
    draft.draft.place = { name: 'Seoul', lat: 37.57, lon: 126.98 }
    draft.toggle({ season: 1, number: 1, name: 'E1', runtime: 49 })
    draft.draft.title = 't'
    await flushPromises()
    await button('Raid 저장').trigger('click')
    await flushPromises()
    expect(has('저장됨')).toBe(true)
    expect(wrapper.find('.setup__overlap').text()).toContain('#1 시즌1 정주행')
  })
})

describe('수정 모드', () => {
  it('?raid=ID 로 열면 저장된 값을 불러와 수정 모드 배너를 보여 준다', async () => {
    await open('/setup?raid=7')
    expect(store.getRaid).toHaveBeenCalledWith(7)
    expect(has('Raid #7 수정')).toBe(true)
    expect(has('수정 모드')).toBe(true)
    expect(has('덮어씁니다')).toBe(true)
    expect(has('신규 모드')).toBe(false)
    expect(wrapper.find('.setup__dirty').exists()).toBe(false) // 방금 불러온 상태는 변경 없음
  })

  it('값을 바꾸면 저장하지 않은 변경이 있다고 알린다', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '21:00'
    await flushPromises()
    expect(wrapper.find('.setup__dirty').text()).toContain('저장하지 않은 변경')
  })

  it('불러오지 못하면 오류를 보여 주고 수정 모드로 들어가지 않는다', async () => {
    store.getRaid.mockRejectedValue(Object.assign(new Error('그 Raid 를 찾지 못했습니다.'), { code: 'NOT_FOUND' }))
    await open('/setup?raid=99')
    expect(has('Raid를 불러오지 못했습니다')).toBe(true)
    expect(has('그 Raid 를 찾지 못했습니다.')).toBe(true)
    expect(draft.mode.value).toBe('new')
  })

  it('덮어쓰기는 2단계: 첫 클릭은 확인만 요청하고, 취소하면 저장하지 않는다', async () => {
    await open('/setup?raid=7')
    await button('Raid 수정 저장').trigger('click')
    expect(has('덮어쓸까요?')).toBe(true)
    expect(store.updateRaid).not.toHaveBeenCalled()
    await button('취소').trigger('click')
    expect(has('덮어쓸까요?')).toBe(false)
    expect(store.updateRaid).not.toHaveBeenCalled()
    expect(store.createRaid).not.toHaveBeenCalled()
  })

  it('"정말 덮어쓰기"를 누르면 그 Raid 를 한 번만 수정한다 (새로 만들지 않는다)', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '22:00'
    await flushPromises()
    await button('Raid 수정 저장').trigger('click')
    await button('정말 덮어쓰기').trigger('click')
    await flushPromises()
    expect(store.updateRaid).toHaveBeenCalledTimes(1)
    expect(store.updateRaid.mock.calls[0][0]).toBe(7)
    expect(store.updateRaid.mock.calls[0][1]).toMatchObject({ start: '22:00' })
    expect(store.createRaid).not.toHaveBeenCalled()
    expect(draft.dirty.value).toBe(false) // 저장했으니 변경 없음
    expect(has('덮어쓸까요?')).toBe(false)
  })

  it('"새 Raid로 저장"은 기존 Raid 를 그대로 두고 새로 만든다', async () => {
    await open('/setup?raid=7')
    draft.draft.title = '복사본'
    await flushPromises()
    await button('새 Raid로 저장').trigger('click')
    await flushPromises()
    expect(store.createRaid).toHaveBeenCalledTimes(1)
    expect(store.updateRaid).not.toHaveBeenCalled()
    expect(draft.draft.raidId).toBe(8) // 이제 새 Raid 를 수정하는 중
    expect(router.currentRoute.value.query.raid).toBe('8') // 주소도 ?raid=7 이 아니라 새 Raid 를 가리킨다
    expect(store.getRaid).toHaveBeenCalledTimes(1) // 처음 #7 을 불러온 한 번뿐
  })

  it('"새 Raid로 저장"이 실패하면 원래 수정 대상(#7)으로 돌아간다', async () => {
    store.createRaid.mockRejectedValue(Object.assign(new Error('실패'), { code: 'UPSTREAM' }))
    await open('/setup?raid=7')
    await button('새 Raid로 저장').trigger('click')
    await flushPromises()
    expect(draft.draft.raidId).toBe(7)
    expect(draft.mode.value).toBe('edit')
    expect(router.currentRoute.value.query.raid).toBe('7') // 실패하면 주소도 그대로
    expect(wrapper.find('.setup__err').text()).toContain('실패')
  })

  it('수정 취소: 변경이 있으면 확인하고, 거절하면 그대로 남는다', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '21:00'
    await flushPromises()
    confirmSpy.mockReturnValue(false)
    await button('수정 취소').trigger('click')
    await flushPromises()
    expect(confirmSpy).toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/setup')
    expect(draft.draft).toMatchObject({ raidId: 7, start: '21:00' })
  })

  it('수정 취소: 승인하면 초안을 버리고 Raids 로 돌아간다 (이동 때 확인이 또 뜨지 않는다)', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '21:00'
    await flushPromises()
    await button('수정 취소').trigger('click')
    await flushPromises()
    expect(confirmSpy).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.path).toBe('/raids')
    expect(draft.mode.value).toBe('new')
    expect(draft.draft.raidId).toBeNull()
  })

  it('변경이 없으면 수정 취소는 묻지 않는다', async () => {
    await open('/setup?raid=7')
    await button('수정 취소').trigger('click')
    await flushPromises()
    expect(confirmSpy).not.toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/raids')
  })
})

describe('화면 이동과 새로고침', () => {
  it('변경이 있는 수정 중에 메뉴로 이동하면 확인하고, 거절하면 머문다', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '21:00'
    await flushPromises()
    confirmSpy.mockReturnValue(false)
    await router.push('/raids')
    expect(confirmSpy).toHaveBeenCalledTimes(1)
    expect(router.currentRoute.value.path).toBe('/setup')
    expect(draft.draft.raidId).toBe(7)
  })

  it('승인하면 이동하고 수정 초안을 버린다 — 이후 새 /setup 은 수정 상태를 이어받지 않는다', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '21:00'
    await flushPromises()
    await router.push('/raids')
    expect(router.currentRoute.value.path).toBe('/raids')
    expect(draft.mode.value).toBe('new')
    wrapper.unmount()
    await open('/setup') // 메뉴로 다시 들어온 Setup
    expect(has('신규 모드')).toBe(true)
    expect(has('수정 모드')).toBe(false)
    expect(draft.draft.raidId).toBeNull()
  })

  it('변경이 없으면 묻지 않고, Analysis 로 가는 이동은 초안을 유지한다', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '21:00'
    await flushPromises()
    await router.push('/analysis')
    expect(confirmSpy).not.toHaveBeenCalled()
    expect(draft.draft).toMatchObject({ raidId: 7, start: '21:00' })
  })

  it('저장하지 않은 작업이 있을 때만 새로고침·탭 닫기 경고를 띄운다', async () => {
    await open('/setup?raid=7')
    const unload = () => {
      const event = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(event)
      return event.defaultPrevented
    }
    expect(unload()).toBe(false) // 변경 없음
    draft.draft.start = '21:00'
    await flushPromises()
    expect(unload()).toBe(true) // 변경 있음
    wrapper.unmount()
    expect(unload()).toBe(false) // 화면이 사라지면 리스너도 정리된다
  })

  it('"처음부터"는 변경이 있으면 확인한 뒤 신규 모드로 초기화한다', async () => {
    await open('/setup?raid=7')
    draft.draft.start = '21:00'
    await flushPromises()
    confirmSpy.mockReturnValue(false)
    await button('처음부터').trigger('click')
    expect(draft.draft.raidId).toBe(7) // 거절하면 그대로
    confirmSpy.mockReturnValue(true)
    await button('처음부터').trigger('click')
    await flushPromises()
    expect(draft.mode.value).toBe('new')
    expect(has('신규 모드')).toBe(true)
  })

  it('판정 요청은 화면이 열려 있는 동안 입력 변화에 따라 자동으로 나간다 (모드와 무관)', async () => {
    const pending = deferred()
    raidApi.judgeRaid.mockReturnValue(pending.promise)
    await open('/setup?raid=7')
    // 저장된 Raid 가 불러와진 뒤 입력이 바뀌므로 디바운스(300ms) 후에 요청이 나간다
    await vi.waitFor(() => expect(raidApi.judgeRaid).toHaveBeenCalled(), { timeout: 2000 })
    expect(raidApi.judgeRaid.mock.calls.at(-1)[0]).toMatchObject({ area: 'Seoul', lat: 37.57, lon: 126.98 })
  })
})
