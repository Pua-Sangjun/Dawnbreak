// 백엔드(/api) 호출 공통 래퍼. 화면에는 서버가 준 사용자용 문장만 올린다 (키·스택트레이스 노출 금지, NF3002).
import { ensureSession, getSessionHeaders, resetSession } from './session'

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

const GENERIC = {
  422: ['BAD_ARGUMENT', '입력값을 확인해 주세요.'],
}

export async function request(path, options = {}, retried = false) {
  const { method = 'GET', params, body, signal } = options
  const query = params
    ? new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''))
    : null
  const url = query && [...query].length ? `${path}?${query}` : path

  try {
    await ensureSession() // 서버가 발급한 소유자·세션. 서버에 닿지 않으면 아래 요청이 같은 오류를 낸다
  } catch {
    /* 아래 fetch 에서 네트워크 오류로 처리된다 */
  }

  let res
  try {
    res = await fetch(url, {
      method,
      signal,
      headers: { ...getSessionHeaders(), ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new ApiError(0, 'NETWORK', '서버에 연결하지 못했습니다.')
  }

  // 서버가 토큰을 모르면(서버 DB 초기화 등) 저장된 값을 버리고 새로 발급받아 한 번만 다시 시도한다
  if (res.status === 401 && !retried) {
    resetSession()
    return request(path, options, true)
  }

  if (res.status === 204) return null
  const data = await res.json().catch(() => null)
  if (res.ok) return data

  const detail = data?.detail
  if (detail && typeof detail === 'object' && !Array.isArray(detail) && detail.code) {
    throw new ApiError(res.status, detail.code, detail.message)
  }
  // 서버가 내려가 있거나 중간에서 막힌 경우(5xx, 본문 없음). 내부 응답 내용은 화면에 올리지 않는다.
  const fallback = res.status >= 500 ? ['UPSTREAM', '서버가 응답하지 않습니다. 잠시 후 다시 시도해 주세요.'] : ['UPSTREAM', '요청을 처리하지 못했습니다.']
  const [code, message] = GENERIC[res.status] || fallback
  throw new ApiError(res.status, code, message)
}
