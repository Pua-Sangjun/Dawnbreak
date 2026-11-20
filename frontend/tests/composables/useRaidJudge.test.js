import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick, ref } from 'vue'

const api = vi.hoisted(() => ({ judgeRaid: vi.fn() }))
vi.mock('../../src/services/raidApi.js', () => api)

import { useRaidJudge } from '../../src/composables/useRaidJudge.js'

const ep = (n, runtime = 50) => ({ season: 1, number: n, name: `E${n}`, runtime, extra: 'x' })
const deferred = () => {
  let resolve, reject
  const promise = new Promise((res, rej) => ((resolve = res), (reject = rej)))
  return { promise, resolve, reject }
}
const verdict = (total) => ({ verdict: 'SUCCESS', total_runtime_min: total })

function setup(overrides = {}, options) {
  const inputs = {
    episodes: ref([ep(1)]), area: ref('Seoul'), lat: ref(37.5), lon: ref(126.9), date: ref('2026-11-20'), start: ref('23:00'),
    ...overrides,
  }
  return { inputs, judge: useRaidJudge(inputs, options) }
}
// 입력을 바꾸고 감시자(watch)가 돌 때까지 기다린다
const change = async (fn) => {
  fn()
  await nextTick()
}
const settle = (ms = 300) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
  vi.useFakeTimers()
  api.judgeRaid.mockReset()
})
afterEach(() => vi.useRealTimers())

describe('요청 보내기', () => {
  it('판정에 필요한 값만 서버로 보낸다 (에피소드 필드 정리, 좌표 포함)', async () => {
    api.judgeRaid.mockResolvedValue(verdict(50))
    const { inputs } = setup()
    await change(() => (inputs.date.value = '2026-11-21'))
    await settle()
    const [payload, signal] = api.judgeRaid.mock.calls[0]
    expect(payload).toEqual({
      episodes: [{ season: 1, number: 1, name: 'E1', runtime: 50 }], // extra 필드는 보내지 않는다
      area: 'Seoul', lat: 37.5, lon: 126.9, date: '2026-11-21', start: '23:00',
    })
    expect(signal).toBeInstanceOf(AbortSignal)
  })

  it('시작 시각이 비어 있으면 null 로 보낸다 (역산만 요청)', async () => {
    api.judgeRaid.mockResolvedValue(verdict(50))
    const { inputs } = setup()
    await change(() => (inputs.start.value = ''))
    await settle()
    expect(api.judgeRaid.mock.calls[0][0].start).toBeNull()
  })

  it('입력이 부족하면 요청하지 않고 이전 결과를 지운다', async () => {
    api.judgeRaid.mockResolvedValue(verdict(50))
    const { inputs, judge } = setup()
    await change(() => (inputs.date.value = '2026-11-21'))
    await settle()
    expect(judge.result.value).toEqual(verdict(50))

    for (const [name, empty] of [['episodes', []], ['area', ''], ['date', '']]) {
      api.judgeRaid.mockClear()
      await change(() => (inputs[name].value = empty))
      await settle()
      expect(api.judgeRaid, name).not.toHaveBeenCalled()
      expect(judge.result.value, name).toBeNull()
    }
  })

  it('immediate 옵션이면 마운트 직후 한 번 계산한다', async () => {
    api.judgeRaid.mockResolvedValue(verdict(50))
    const { judge } = setup({}, { immediate: true })
    await settle(0)
    expect(api.judgeRaid).toHaveBeenCalledTimes(1)
    expect(judge.result.value).toEqual(verdict(50))
  })
})

describe('최신 요청 우선', () => {
  it('짧은 시간에 여러 번 바뀌면 마지막 입력으로 한 번만 보낸다 (debounce)', async () => {
    api.judgeRaid.mockResolvedValue(verdict(150))
    const { inputs } = setup()
    for (let n = 2; n <= 4; n++) {
      await change(() => (inputs.episodes.value = Array.from({ length: n }, (_, i) => ep(i + 1))))
      await settle(100)
    }
    expect(api.judgeRaid).not.toHaveBeenCalled() // 아직 마지막 변경 후 300ms 가 지나지 않았다
    await settle(200)
    expect(api.judgeRaid).toHaveBeenCalledTimes(1)
    expect(api.judgeRaid.mock.calls[0][0].episodes).toHaveLength(4)
  })

  it('이전 요청이 진행 중이면 취소하고, 늦게 도착한 옛 응답은 버린다', async () => {
    const first = deferred()
    const second = deferred()
    api.judgeRaid.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const { inputs, judge } = setup()

    await change(() => (inputs.episodes.value = [ep(1), ep(2)]))
    await settle() // 첫 요청이 나가고 응답을 기다리는 중
    await change(() => (inputs.episodes.value = [ep(1), ep(2), ep(3)]))
    await settle() // 새 입력 → 두 번째 요청

    expect(api.judgeRaid.mock.calls[0][1].aborted).toBe(true) // 옛 요청은 취소되었다
    second.resolve(verdict(150))
    await settle(0)
    first.resolve(verdict(100)) // 옛 응답이 뒤늦게 도착해도
    await settle(0)
    expect(judge.result.value).toEqual(verdict(150)) // 화면은 최신 입력의 결과다
    expect(judge.loading.value).toBe(false)
  })

  it('옛 요청이 끝나도 새 요청이 진행 중이면 로딩을 끄지 않는다', async () => {
    const first = deferred()
    const second = deferred()
    api.judgeRaid.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise)
    const { inputs, judge } = setup()
    await change(() => (inputs.episodes.value = [ep(1), ep(2)]))
    await settle()
    await change(() => (inputs.episodes.value = [ep(1)]))
    await settle()
    first.resolve(verdict(100))
    await settle(0)
    expect(judge.loading.value).toBe(true)
    second.resolve(verdict(50))
    await settle(0)
    expect(judge.loading.value).toBe(false)
  })

  it('옛 요청의 오류는 최신 결과를 건드리지 않는다', async () => {
    const first = deferred()
    api.judgeRaid.mockReturnValueOnce(first.promise).mockResolvedValueOnce(verdict(50))
    const { inputs, judge } = setup()
    await change(() => (inputs.episodes.value = [ep(1), ep(2)]))
    await settle()
    await change(() => (inputs.episodes.value = [ep(1)]))
    await settle()
    first.reject(new Error('옛 요청 실패'))
    await settle(0)
    expect(judge.result.value).toEqual(verdict(50))
    expect(judge.error.value).toBeNull()
  })
})

describe('오류와 취소', () => {
  it('오류가 나면 이전 판정을 지우고 오류를 보여 주며, 다음 성공에서 오류가 사라진다', async () => {
    const failure = Object.assign(new Error('그 도시를 찾지 못했습니다.'), { code: 'NO_RESULT' })
    api.judgeRaid.mockResolvedValueOnce(verdict(50)).mockRejectedValueOnce(failure).mockResolvedValueOnce(verdict(60))
    const { inputs, judge } = setup()
    await change(() => (inputs.start.value = '22:00'))
    await settle()
    expect(judge.result.value).toEqual(verdict(50))

    await change(() => (inputs.area.value = 'Atlantis'))
    await settle()
    expect(judge.result.value).toBeNull() // 실패한 입력에 옛 판정을 남기지 않는다
    expect(judge.error.value).toBe(failure)
    expect(judge.loading.value).toBe(false)

    await change(() => (inputs.area.value = 'Seoul'))
    await settle()
    expect(judge.error.value).toBeNull()
    expect(judge.result.value).toEqual(verdict(60))
  })

  it('취소(AbortError)는 오류로 보이지 않는다', async () => {
    api.judgeRaid.mockRejectedValue(new DOMException('Aborted', 'AbortError'))
    const { inputs, judge } = setup()
    await change(() => (inputs.start.value = '22:00'))
    await settle()
    expect(judge.error.value).toBeNull()
  })

  it('dispose 하면 감시를 멈추고 진행 중인 요청을 취소한다', async () => {
    const pending = deferred()
    api.judgeRaid.mockReturnValue(pending.promise)
    const { inputs, judge } = setup()
    await change(() => (inputs.start.value = '22:00'))
    await settle()
    judge.dispose()
    expect(api.judgeRaid.mock.calls[0][1].aborted).toBe(true)
    api.judgeRaid.mockClear()
    await change(() => (inputs.start.value = '21:00'))
    await settle()
    expect(api.judgeRaid).not.toHaveBeenCalled()
  })
})
