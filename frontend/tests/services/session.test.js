import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// 모듈 상태(메모리)를 매 테스트마다 새로 만들기 위해 가져올 때마다 모듈을 초기화한다
async function load() {
  vi.resetModules()
  return import('../../src/services/session.js')
}

const reply = (body, ok = true) => Promise.resolve({ ok, status: ok ? 200 : 500, json: () => Promise.resolve(body) })
let fetchMock

beforeEach(() => {
  localStorage.clear()
  sessionStorage.clear()
  fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const sentHeaders = (call = 0) => fetchMock.mock.calls[call][1].headers

describe('session bootstrap (서버가 발급한 소유자·세션)', () => {
  it('첫 방문: 헤더 없이 요청하고, 받은 소유자 토큰은 localStorage·세션 id 는 sessionStorage 에 둔다', async () => {
    fetchMock.mockReturnValue(reply({ session_id: 's-aaa', owner_token: 'tok-1', reused: false }))
    const s = await load()
    await s.ensureSession()
    expect(fetchMock).toHaveBeenCalledWith('/api/session', { method: 'POST', headers: {} })
    expect(localStorage.getItem('dawnbreak.owner')).toBe('tok-1')
    expect(sessionStorage.getItem('dawnbreak.session')).toBe('s-aaa')
    expect(s.getSessionHeaders()).toEqual({ 'X-Owner-Token': 'tok-1', 'X-Session-Id': 's-aaa' })
    expect(s.getSessionId()).toBe('s-aaa')
  })

  it('새로고침: 저장된 값을 서버에 보내 같은 세션을 이어 쓴다 (토큰은 다시 받지 않는다)', async () => {
    localStorage.setItem('dawnbreak.owner', 'tok-1')
    sessionStorage.setItem('dawnbreak.session', 's-aaa')
    fetchMock.mockReturnValue(reply({ session_id: 's-aaa', owner_token: null, reused: true }))
    const s = await load()
    const result = await s.ensureSession()
    expect(sentHeaders()).toEqual({ 'X-Owner-Token': 'tok-1', 'X-Session-Id': 's-aaa' })
    expect(result).toEqual({ sessionId: 's-aaa', reused: true })
    expect(localStorage.getItem('dawnbreak.owner')).toBe('tok-1')
  })

  it('새 탭: 소유자 토큰만 있으면 같은 소유자로 새 세션을 받는다', async () => {
    localStorage.setItem('dawnbreak.owner', 'tok-1')
    fetchMock.mockReturnValue(reply({ session_id: 's-new', owner_token: null, reused: false }))
    const s = await load()
    await s.ensureSession()
    expect(sentHeaders()).toEqual({ 'X-Owner-Token': 'tok-1' })
    expect(sessionStorage.getItem('dawnbreak.session')).toBe('s-new')
    expect(localStorage.getItem('dawnbreak.owner')).toBe('tok-1')
  })

  it('서버가 토큰을 모르면(DB 초기화 등) 새로 내려준 토큰으로 바꾼다', async () => {
    localStorage.setItem('dawnbreak.owner', 'stale')
    sessionStorage.setItem('dawnbreak.session', 's-stale')
    fetchMock.mockReturnValue(reply({ session_id: 's-fresh', owner_token: 'tok-new', reused: false }))
    const s = await load()
    await s.ensureSession()
    expect(localStorage.getItem('dawnbreak.owner')).toBe('tok-new')
    expect(sessionStorage.getItem('dawnbreak.session')).toBe('s-fresh')
  })

  it('동시에 여러 번 불러도 서버 요청은 한 번이다', async () => {
    fetchMock.mockReturnValue(reply({ session_id: 's-1', owner_token: 't', reused: false }))
    const s = await load()
    await Promise.all([s.ensureSession(), s.ensureSession(), s.ensureSession()])
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('서버에 닿지 못하면 실패하고, 다음 호출에서 다시 시도한다', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch')).mockReturnValueOnce(reply({ session_id: 's-1', owner_token: 't', reused: false }))
    const s = await load()
    await expect(s.ensureSession()).rejects.toThrow()
    expect(s.getSessionId()).toBeNull()
    await expect(s.ensureSession()).resolves.toEqual({ sessionId: 's-1', reused: false })
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('서버가 오류(5xx)를 주면 실패로 다루고 값을 저장하지 않는다', async () => {
    fetchMock.mockReturnValue(reply({}, false))
    const s = await load()
    await expect(s.ensureSession()).rejects.toThrow()
    expect(localStorage.getItem('dawnbreak.owner')).toBeNull()
  })

  it('resetSession 은 저장된 값을 모두 버리고, 다음 발급은 헤더 없이 시작한다', async () => {
    fetchMock.mockReturnValue(reply({ session_id: 's-1', owner_token: 'tok', reused: false }))
    const s = await load()
    await s.ensureSession()
    s.resetSession()
    expect(localStorage.getItem('dawnbreak.owner')).toBeNull()
    expect(sessionStorage.getItem('dawnbreak.session')).toBeNull()
    expect(s.getSessionHeaders()).toEqual({})
    await s.ensureSession()
    expect(sentHeaders(1)).toEqual({})
  })

  it('저장소를 쓸 수 없어도(차단됨) 메모리로 계속 동작한다', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    fetchMock.mockReturnValue(reply({ session_id: 's-mem', owner_token: 'tok-mem', reused: false }))
    const s = await load()
    await expect(s.ensureSession()).resolves.toBeTruthy()
    expect(s.getSessionHeaders()).toEqual({ 'X-Owner-Token': 'tok-mem', 'X-Session-Id': 's-mem' })
  })

  it('클라이언트는 세션 id 를 스스로 만들지 않는다 (저장된 값이 없으면 헤더를 보내지 않는다)', async () => {
    fetchMock.mockReturnValue(reply({ session_id: 's-srv', owner_token: 't', reused: false }))
    const s = await load()
    await s.ensureSession()
    expect(sentHeaders()['X-Session-Id']).toBeUndefined()
    expect(s.getSessionId()).toBe('s-srv') // 서버가 준 값만 쓴다
  })
})
