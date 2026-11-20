import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'

const api = vi.hoisted(() => ({ listRaids: vi.fn() }))
vi.mock('../../src/services/raidStoreApi.js', () => api)

import { useRaidList } from '../../src/composables/useRaidList.js'

// onUnmounted 를 쓰는 composable 은 컴포넌트 안에서 실행해야 한다
function withSetup() {
  let result
  const wrapper = mount(defineComponent({ setup() { result = useRaidList(); return () => h('div') } }))
  return { list: result, wrapper }
}
const deferred = () => {
  let resolve, reject
  const promise = new Promise((res, rej) => ((resolve = res), (reject = rej)))
  return { promise, resolve, reject }
}
const raid = (id) => ({ id, title: `raid ${id}` })

beforeEach(() => {
  api.listRaids.mockReset() // 값을 반환하지 않는다 — 반환한 함수는 Vitest 가 정리 함수로 실행한다
})

describe('useRaidList: 로딩 · 빈 상태 · 오류', () => {
  it('처음에는 로딩 중이고, 성공하면 목록이 채워진다', async () => {
    api.listRaids.mockResolvedValue([raid(1), raid(2)])
    const { list } = withSetup()
    expect(list.loading.value).toBe(true)
    await list.load()
    expect(list.loading.value).toBe(false)
    expect(list.raids.value.map((r) => r.id)).toEqual([1, 2])
    expect(list.error.value).toBeNull()
  })

  it('빈 목록은 오류가 아니라 빈 상태다', async () => {
    api.listRaids.mockResolvedValue([])
    const { list } = withSetup()
    await list.load()
    expect(list.raids.value).toEqual([])
    expect(list.error.value).toBeNull()
    expect(list.loading.value).toBe(false)
  })

  it('오류가 나면 오류를 보관하고, 다시 불러와 성공하면 오류가 사라진다', async () => {
    const failure = Object.assign(new Error('서버가 응답하지 않습니다.'), { code: 'UPSTREAM' })
    api.listRaids.mockRejectedValueOnce(failure).mockResolvedValueOnce([raid(1)])
    const { list } = withSetup()
    await list.load()
    expect(list.error.value).toBe(failure)
    expect(list.loading.value).toBe(false)
    await list.load()
    expect(list.error.value).toBeNull()
    expect(list.raids.value).toHaveLength(1)
  })

  it('오류가 나도 이전에 받은 목록은 지우지 않는다', async () => {
    api.listRaids.mockResolvedValueOnce([raid(1)]).mockRejectedValueOnce(new Error('x'))
    const { list } = withSetup()
    await list.load()
    await list.load()
    expect(list.raids.value).toHaveLength(1)
    expect(list.error.value).toBeTruthy()
  })
})

describe('useRaidList: 최신 응답 우선', () => {
  it('늦게 도착한 옛 응답은 버린다', async () => {
    const first = deferred()
    const second = deferred()
    api.listRaids.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const { list } = withSetup()
    const p1 = list.load()
    const p2 = list.load()
    second.resolve([raid(2)])
    await p2
    first.resolve([raid(1)])
    await p1
    expect(list.raids.value.map((r) => r.id)).toEqual([2])
    expect(list.loading.value).toBe(false)
  })

  it('새 요청을 시작하면 이전 요청을 취소하고, 컴포넌트가 사라지면 진행 중인 요청도 취소한다', async () => {
    api.listRaids.mockReturnValue(deferred().promise)
    const { list, wrapper } = withSetup()
    list.load()
    const firstSignal = api.listRaids.mock.calls[0][0]
    list.load()
    expect(firstSignal.aborted).toBe(true)
    const secondSignal = api.listRaids.mock.calls[1][0]
    expect(secondSignal.aborted).toBe(false)
    wrapper.unmount()
    expect(secondSignal.aborted).toBe(true)
  })

  it('취소된 요청의 AbortError 는 오류로 보이지 않는다', async () => {
    api.listRaids.mockRejectedValue(new DOMException('Aborted', 'AbortError'))
    const { list } = withSetup()
    await list.load()
    expect(list.error.value).toBeNull()
  })
})
