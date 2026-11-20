import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { nextTick } from 'vue'
import { mount } from '@vue/test-utils'
import { ApiError } from '../../src/services/http.js'
import { deferred } from '../helpers.js'

const api = vi.hoisted(() => ({ sendMessage: vi.fn(), getRun: vi.fn(), cancelRun: vi.fn(), getHistory: vi.fn(), clearHistory: vi.fn() }))
vi.mock('../../src/services/chatApi.js', () => api)

import { POLL_MS, useChat } from '../../src/composables/useChat.js'

const STEPS = ['analyze', 'plan', 'execute', 'judge', 'respond']
const run = (status, steps = {}, extra = {}) => ({
  id: 'run-1', status, updated_at: String(Math.random()), replans: [], tool_calls: [],
  steps: STEPS.map((name) => ({ name, status: steps[name] ?? 'pending', attempts: 0, duration_ms: null, summary: null })), ...extra,
})
const history = (messages = [], active_run = null) => ({ messages, active_run })
const msg = (id, role, text) => ({ id, role, text, kind: role === 'user' ? 'user' : 'info', card: null })

// onUnmounted 가 실제로 동작하도록 컴포넌트에 마운트해서 쓴다
let chat, wrapper
function setup() {
  wrapper = mount({ setup() { chat = useChat(); return {} }, template: '<div />' })
  return chat
}
const tick = (ms = POLL_MS) => vi.advanceTimersByTimeAsync(ms)

beforeEach(() => {
  vi.useFakeTimers()
  Object.values(api).forEach((fn) => fn.mockReset())
  api.getHistory.mockResolvedValue(history())
})
afterEach(() => {
  wrapper?.unmount()
  wrapper = null
  vi.useRealTimers()
})

describe('대화 기록', () => {
  it('서버에 저장된 대화를 불러온다', async () => {
    api.getHistory.mockResolvedValue(history([msg('m-1', 'user', '안녕'), msg('m-2', 'assistant', '반가워요')]))
    setup()
    await chat.loadHistory()
    expect(chat.messages.value.map((m) => m.text)).toEqual(['안녕', '반가워요'])
    expect(chat.loading.value).toBe(false)
  })

  it('진행 중인 실행이 있으면 화면에 돌아와도 이어서 따라간다', async () => {
    api.getHistory.mockResolvedValue(history([], 'run-1'))
    api.getRun.mockResolvedValue(run('running', { analyze: 'done', plan: 'running' }))
    setup()
    await chat.loadHistory()
    expect(chat.busy.value).toBe(true)
    expect(chat.run.value.steps[1].status).toBe('running')
  })

  it('기록을 못 불러오면 오류를 보이고 입력은 막지 않는다', async () => {
    api.getHistory.mockRejectedValue(new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.'))
    setup()
    await chat.loadHistory()
    expect(chat.error.value.message).toContain('연결')
    expect(chat.busy.value).toBe(false)
  })
})

describe('전송과 진행 상태', () => {
  it('보낸 메시지를 바로 보여 주고, 진행 표시는 서버가 준 단계 그대로다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1', status: 'queued' })
    api.getRun
      .mockResolvedValueOnce(run('running', { analyze: 'running' }))
      .mockResolvedValueOnce(run('running', { analyze: 'done', plan: 'done', execute: 'running' }))
      .mockResolvedValue(run('completed', Object.fromEntries(STEPS.map((s) => [s, 'done']))))
    api.getHistory.mockResolvedValueOnce(history()).mockResolvedValue(history([msg('m-1', 'user', '내일 서울'), msg('m-2', 'assistant', '답변')]))
    setup()
    await chat.loadHistory()

    await chat.send('  내일 서울  ')
    expect(chat.messages.value.at(-1)).toMatchObject({ role: 'user', text: '내일 서울', local: true })
    expect(chat.busy.value).toBe(true)
    expect(chat.run.value.steps.map((s) => s.status)).toEqual(['running', 'pending', 'pending', 'pending', 'pending'])

    await tick() // 서버가 단계를 바꾸기 전에는 화면도 바뀌지 않는다 → 두 번째 응답이 오기 전까지 같은 상태
    expect(chat.run.value.steps.map((s) => s.status)).toEqual(['done', 'done', 'running', 'pending', 'pending'])

    await tick()
    expect(chat.busy.value).toBe(false)
    expect(chat.messages.value.map((m) => m.id)).toEqual(['m-1', 'm-2']) // 서버 기록으로 교체된다
    const calls = api.getRun.mock.calls.length
    await tick(POLL_MS * 5)
    expect(api.getRun).toHaveBeenCalledTimes(calls) // 끝난 뒤에는 더 묻지 않는다
  })

  it('빈 메시지와 처리 중의 두 번째 전송은 보내지 않는다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running'))
    setup()
    expect(await chat.send('   ')).toBe(false)
    await chat.send('첫 번째')
    expect(await chat.send('두 번째')).toBe(false)
    expect(api.sendMessage).toHaveBeenCalledTimes(1)
  })

  it('전송에 실패하면 오류와 실패 표시를 남기고, 다시 시도하면 같은 메시지를 한 번만 보낸다', async () => {
    api.sendMessage.mockRejectedValueOnce(new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.')).mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('completed'))
    api.getHistory.mockResolvedValue(history([msg('m-1', 'user', '재시도 테스트'), msg('m-2', 'assistant', '답변')]))
    setup()
    expect(await chat.send('재시도 테스트')).toBe(false)
    expect(chat.error.value.code).toBe('NETWORK')
    expect(chat.messages.value[0]).toMatchObject({ failed: true, text: '재시도 테스트' })
    await chat.retry()
    await tick()
    expect(api.sendMessage).toHaveBeenCalledTimes(2)
    expect(api.sendMessage.mock.calls[1][0]).toBe('재시도 테스트')
    expect(chat.messages.value.filter((m) => m.text === '재시도 테스트')).toHaveLength(1)
    expect(chat.error.value).toBeNull()
  })

  it('이미 처리 중이면(409) 서버 문장을 그대로 보여 준다', async () => {
    api.sendMessage.mockRejectedValue(new ApiError(409, 'RUN_IN_PROGRESS', '이전 요청을 처리 중이에요. 끝난 뒤 다시 보내 주세요.'))
    setup()
    await chat.send('중복')
    expect(chat.error.value.message).toContain('처리 중')
    expect(chat.busy.value).toBe(false)
  })

  it('실패로 끝난 실행은 서버가 만든 안전한 문장을 기록으로 보여 준다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('failed', { analyze: 'failed' }, { error: { code: 'TIMEOUT', message: '응답이 너무 오래 걸려 중단했어요.' } }))
    api.getHistory.mockResolvedValue(history([msg('m-1', 'user', '요청'), { ...msg('m-2', 'assistant', '응답이 너무 오래 걸려 중단했어요.'), kind: 'error' }]))
    setup()
    await chat.send('요청')
    await tick(0)
    expect(chat.busy.value).toBe(false)
    expect(chat.messages.value.at(-1)).toMatchObject({ kind: 'error', text: '응답이 너무 오래 걸려 중단했어요.' })
  })
})

describe('폴링 오류', () => {
  it('일시적인 한두 번의 실패는 견디고, 연속 3번 실패하면 멈춘 뒤 이어서 볼 수 있다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    const down = new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.')
    api.getRun.mockRejectedValueOnce(down).mockResolvedValueOnce(run('running')).mockRejectedValue(down)
    setup()
    await chat.send('폴링')
    await tick(POLL_MS * 2) // 첫 실패 후 정상 응답 → 오류 아님
    expect(chat.error.value).toBeNull()
    await tick(POLL_MS * 20)
    expect(chat.error.value.code).toBe('NETWORK')
    expect(chat.busy.value).toBe(false)
    const stopped = api.getRun.mock.calls.length
    await tick(POLL_MS * 10)
    expect(api.getRun).toHaveBeenCalledTimes(stopped) // 멈춘 뒤에는 계속 두드리지 않는다

    api.getRun.mockResolvedValue(run('completed'))
    await chat.retry()
    await tick(0)
    expect(chat.error.value).toBeNull()
    expect(api.sendMessage).toHaveBeenCalledTimes(1) // 같은 실행을 이어서 볼 뿐 다시 보내지 않는다
  })

  it('서버가 실행을 잊었으면(404) 멈추고 오류를 보인다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockRejectedValue(new ApiError(404, 'NOT_FOUND', '찾을 수 없는 실행입니다.'))
    setup()
    await chat.send('사라진 실행')
    await tick(0)
    expect(chat.error.value.code).toBe('RUN_LOST')
    expect(chat.busy.value).toBe(false)
  })

  it('서버가 재시작되어 이어 보려던 실행이 사라졌으면 "다시 시도" 한 번으로 같은 요청을 다시 보낸다', async () => {
    api.sendMessage.mockResolvedValueOnce({ run_id: 'run-1' }).mockResolvedValueOnce({ run_id: 'run-2' })
    const down = new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.')
    api.getRun.mockRejectedValueOnce(down).mockRejectedValueOnce(down).mockRejectedValueOnce(down)                      // 서버가 내려간 동안
      .mockRejectedValueOnce(new ApiError(404, 'NOT_FOUND', '찾을 수 없는 실행입니다.'))                                  // 되살아난 서버는 이전 실행을 모른다
      .mockResolvedValue(run('completed'))
    api.getHistory.mockResolvedValue(history([msg('m-1', 'user', '복구 요청'), msg('m-2', 'assistant', '답변')]))
    setup()
    await chat.send('복구 요청')
    await tick(POLL_MS * 20)
    expect(chat.error.value.code).toBe('NETWORK')
    await chat.retry()
    await tick(POLL_MS * 5)
    expect(api.sendMessage).toHaveBeenCalledTimes(2)                   // 한 번의 재시도로 같은 요청을 다시 보냈다
    expect(api.sendMessage.mock.calls[1][0]).toBe('복구 요청')
    expect(chat.error.value).toBeNull()
    expect(chat.messages.value.map((m) => m.id)).toEqual(['m-1', 'm-2'])
  })

  it('이어 보는 중이 아닐 때 실행이 사라지면 자동으로 다시 보내지 않고 이유를 알려 준다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockRejectedValue(new ApiError(404, 'NOT_FOUND', '찾을 수 없는 실행입니다.'))
    setup()
    await chat.send('사라진 실행')
    await tick(0)
    expect(chat.error.value.code).toBe('RUN_LOST')
    expect(chat.error.value.message).toContain('다시 시작')
    expect(api.sendMessage).toHaveBeenCalledTimes(1)
  })

  it('화면을 떠나면 폴링을 멈춘다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running'))
    setup()
    await chat.send('떠나기')
    await tick(POLL_MS * 2)
    wrapper.unmount()
    const calls = api.getRun.mock.calls.length
    await tick(POLL_MS * 10)
    expect(api.getRun).toHaveBeenCalledTimes(calls)
  })
})

describe('늦게 도착한 응답', () => {
  it('화면을 떠난 뒤에 도착한 응답은 상태를 바꾸거나 새 폴링을 만들지 않는다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    const late = deferred()
    api.getRun.mockReturnValueOnce(late.promise)
    setup()
    await chat.send('늦은 응답')
    wrapper.unmount()
    late.resolve(run('running', { analyze: 'running' }))
    await tick(POLL_MS * 5)
    expect(api.getRun).toHaveBeenCalledTimes(1)
    expect(chat.run.value).toBeNull()
  })

  it('다시 시도하면 실패한 메시지는 지워지고 새로 보낸 메시지 하나만 남는다 (기록 갱신 전에도)', async () => {
    api.sendMessage.mockRejectedValueOnce(new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.')).mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running'))
    setup()
    await chat.send('중복 방지')
    await chat.retry()
    const mine = chat.messages.value.filter((m) => m.text === '중복 방지')
    expect(mine).toHaveLength(1)
    expect(mine[0].failed).toBeUndefined()
  })
})

describe('취소·지우기', () => {
  it('처리 중인 실행을 취소 요청한다', async () => {
    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running'))
    api.cancelRun.mockResolvedValue({ cancelled: true })
    setup()
    await chat.send('취소할 요청')
    await chat.cancel()
    expect(api.cancelRun).toHaveBeenCalledWith('run-1')
  })

  it('처리 중이 아닐 때 취소는 아무것도 하지 않는다', async () => {
    setup()
    await chat.cancel()
    expect(api.cancelRun).not.toHaveBeenCalled()
  })

  it('지우는 중(서버 응답 대기)에 새 요청을 보내면 새 요청의 메시지와 재시도 내용을 지우지 않는다', async () => {
    const pending = deferred()
    api.getHistory.mockResolvedValue(history([msg('m-1', 'user', '이전')]))
    api.clearHistory.mockReturnValue(pending.promise)
    api.sendMessage.mockRejectedValueOnce(new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.')).mockResolvedValue({ run_id: 'run-9' })
    api.getRun.mockResolvedValue(run('completed'))
    setup()
    await chat.loadHistory()
    const clearing = chat.clear()                 // 서버 응답을 기다리는 중
    await chat.send('새 요청')                     // 그 사이에 새 요청 (전송 실패)
    pending.resolve({ cleared: true })
    await clearing
    expect(chat.messages.value.some((m) => m.text === '새 요청')).toBe(true)   // 새 요청의 메시지가 지워지지 않았다
    await chat.retry()                            // 재시도가 재전송할 내용(lastText)이 살아 있다
    expect(api.sendMessage).toHaveBeenCalledTimes(2)
    expect(api.sendMessage.mock.calls[1][0]).toBe('새 요청')
  })

  it('대화를 지우면 기록과 진행 상태가 비워진다 (처리 중에는 지우지 않는다)', async () => {
    api.getHistory.mockResolvedValue(history([msg('m-1', 'user', 'a')]))
    api.clearHistory.mockResolvedValue({ cleared: true })
    setup()
    await chat.loadHistory()
    await chat.clear()
    await nextTick()
    expect(chat.messages.value).toEqual([])
    expect(chat.run.value).toBeNull()

    api.sendMessage.mockResolvedValue({ run_id: 'run-1' })
    api.getRun.mockResolvedValue(run('running'))
    await chat.send('진행')
    api.clearHistory.mockClear()
    await chat.clear()
    expect(api.clearHistory).not.toHaveBeenCalled()
  })
})
