import { beforeEach, describe, expect, it, vi } from 'vitest'

const session = vi.hoisted(() => ({
  ensureSession: vi.fn(),
  getSessionHeaders: vi.fn(),
  resetSession: vi.fn(),
}))
vi.mock('../../src/services/session.js', () => session)

import { ApiError, request } from '../../src/services/http.js'

const res = (status, body, { json = true } = {}) => ({
  ok: status >= 200 && status < 300,
  status,
  json: json ? () => Promise.resolve(body) : () => Promise.reject(new SyntaxError('not json')),
})
let fetchMock

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
  session.ensureSession.mockReset().mockResolvedValue({})
  session.getSessionHeaders.mockReset().mockReturnValue({ 'X-Owner-Token': 'tok', 'X-Session-Id': 's-1' })
  session.resetSession.mockReset()
})

describe('요청 만들기', () => {
  it('세션 헤더를 붙이고, 본문이 있으면 JSON 으로 보낸다', async () => {
    fetchMock.mockResolvedValue(res(200, { ok: 1 }))
    await expect(request('/api/raids', { method: 'POST', body: { a: 1 } })).resolves.toEqual({ ok: 1 })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/raids')
    expect(init.method).toBe('POST')
    expect(init.headers).toEqual({ 'X-Owner-Token': 'tok', 'X-Session-Id': 's-1', 'Content-Type': 'application/json' })
    expect(init.body).toBe('{"a":1}')
  })

  it('쿼리에서 비어 있는 값(undefined·null·빈 문자열)은 뺀다', async () => {
    fetchMock.mockResolvedValue(res(200, {}))
    await request('/api/x', { params: { a: 1, b: undefined, c: null, d: '', e: 0 } })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/x?a=1&e=0')
    await request('/api/y', { params: { only: '' } })
    expect(fetchMock.mock.calls[1][0]).toBe('/api/y')
  })

  it('204 는 null 이다', async () => {
    fetchMock.mockResolvedValue(res(204))
    await expect(request('/api/raids/1', { method: 'DELETE' })).resolves.toBeNull()
  })

  it('세션 발급이 실패해도 요청 자체는 시도한다 (오류는 그 요청이 낸다)', async () => {
    session.ensureSession.mockRejectedValue(new Error('down'))
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(request('/api/x')).rejects.toMatchObject({ code: 'NETWORK' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})

describe('오류 처리 (사용자에게는 안전한 문장만)', () => {
  it('서버가 준 {code, message} 를 그대로 올린다', async () => {
    fetchMock.mockResolvedValue(res(404, { detail: { code: 'NO_RESULT', message: '그 도시를 찾지 못했습니다.' } }))
    const error = await request('/api/places').catch((e) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 404, code: 'NO_RESULT', message: '그 도시를 찾지 못했습니다.' })
  })

  it('422 검증 오류의 상세(목록)는 노출하지 않는다', async () => {
    fetchMock.mockResolvedValue(res(422, { detail: [{ loc: ['body', 'start'], msg: 'string does not match pattern', input: 'secret' }] }))
    const error = await request('/api/raids', { method: 'POST', body: {} }).catch((e) => e)
    expect(error).toMatchObject({ status: 422, code: 'BAD_ARGUMENT', message: '입력값을 확인해 주세요.' })
    expect(JSON.stringify(error)).not.toContain('secret')
  })

  it('5xx(본문 없음·HTML)는 서버 응답 없음 문구로, 내부 내용은 올리지 않는다', async () => {
    fetchMock.mockResolvedValue(res(502, null, { json: false }))
    const error = await request('/api/raids').catch((e) => e)
    expect(error).toMatchObject({ status: 502, code: 'UPSTREAM', message: '서버가 응답하지 않습니다. 잠시 후 다시 시도해 주세요.' })
    fetchMock.mockResolvedValue(res(500, { detail: 'Traceback (most recent call last): File "/app/main.py"' }))
    const leaked = await request('/api/raids').catch((e) => e)
    expect(leaked.message).not.toMatch(/Traceback|main\.py/)
  })

  it('그 밖의 4xx 는 일반 문구다', async () => {
    fetchMock.mockResolvedValue(res(403, { detail: 'nope' }))
    await expect(request('/api/x')).rejects.toMatchObject({ code: 'UPSTREAM', message: '요청을 처리하지 못했습니다.' })
  })

  it('네트워크 실패는 NETWORK, 취소(AbortError)는 그대로 던진다', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(request('/api/x')).rejects.toMatchObject({ status: 0, code: 'NETWORK', message: '서버에 연결하지 못했습니다.' })
    fetchMock.mockRejectedValueOnce(new DOMException('Aborted', 'AbortError'))
    await expect(request('/api/x')).rejects.toMatchObject({ name: 'AbortError' })
  })
})

describe('401 복구: 한 번만 재발급 후 재시도', () => {
  it('토큰이 거부되면 저장된 세션을 버리고 새로 발급받아 다시 보낸다', async () => {
    fetchMock.mockResolvedValueOnce(res(401, { detail: { code: 'UNAUTHORIZED', message: 'x' } })).mockResolvedValueOnce(res(200, { raids: [] }))
    await expect(request('/api/raids')).resolves.toEqual({ raids: [] })
    expect(session.resetSession).toHaveBeenCalledTimes(1)
    expect(session.ensureSession).toHaveBeenCalledTimes(2) // 처음 한 번 + 재발급 뒤 한 번
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('재시도해도 401 이면 멈춘다 (무한 반복 없음)', async () => {
    // 재시도가 폭주하면 테스트 러너가 멈추지 않도록, 가짜 서버가 5번째 호출에서 스스로 끊는다
    let calls = 0
    fetchMock.mockImplementation(async () => {
      if (++calls > 5) throw new TypeError('runaway retry')
      return res(401, { detail: { code: 'UNAUTHORIZED', message: '세션을 확인할 수 없습니다.' } })
    })
    await expect(request('/api/raids')).rejects.toMatchObject({ status: 401, code: 'UNAUTHORIZED', message: '세션을 확인할 수 없습니다.' })
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(session.resetSession).toHaveBeenCalledTimes(1)
  })
})
