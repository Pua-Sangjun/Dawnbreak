// 서버가 발급한 소유자·세션을 관리한다. 클라이언트가 세션 id 를 스스로 만들지 않는다.
//
// - 소유자 토큰(비밀): 이 브라우저를 나타낸다. localStorage 에 두어 탭·재시작을 넘어 같은 소유자로 이어진다.
//   로그 조회·삭제와 Raid API 는 이 토큰이 있어야 한다. (다른 웹사이트는 이 값을 읽을 수 없다.)
// - 세션 id: 탭 하나. sessionStorage 에 두어 새로고침해도 같은 탭이면 유지된다 (서버가 소유 여부를 확인한다).
// 저장소를 쓸 수 없는 환경(사생활 보호 모드 등)에서는 메모리에만 두고, 이 경우 기록 이력은 이 페이지 로드 동안만 이어진다.

const OWNER_KEY = 'dawnbreak.owner'
const SESSION_KEY = 'dawnbreak.session'

const state = { ownerToken: null, sessionId: null, ready: null }

function read(storage, key) {
  try {
    return globalThis[storage].getItem(key)
  } catch {
    return null
  }
}
function write(storage, key, value) {
  try {
    globalThis[storage].setItem(key, value)
  } catch {
    /* 저장하지 못해도 메모리 값으로 계속 동작한다 */
  }
}
function remove(storage, key) {
  try {
    globalThis[storage].removeItem(key)
  } catch {
    /* 무시 */
  }
}

async function bootstrap() {
  const ownerToken = state.ownerToken ?? read('localStorage', OWNER_KEY)
  const sessionId = state.sessionId ?? read('sessionStorage', SESSION_KEY)
  const headers = {}
  if (ownerToken) headers['X-Owner-Token'] = ownerToken
  if (sessionId) headers['X-Session-Id'] = sessionId

  const res = await fetch('/api/session', { method: 'POST', headers })
  if (!res.ok) throw new Error(`session ${res.status}`)
  const data = await res.json()

  // 서버가 이 토큰을 모르면(DB 초기화 등) 새 소유자와 토큰을 내려준다 — 그때만 바꾼다
  state.ownerToken = data.owner_token ?? ownerToken
  if (data.owner_token) write('localStorage', OWNER_KEY, data.owner_token)
  state.sessionId = data.session_id
  write('sessionStorage', SESSION_KEY, data.session_id)
  return { sessionId: state.sessionId, reused: data.reused }
}

// 첫 호출에서 서버에 세션을 요청하고, 이후에는 같은 결과를 돌려준다. 실패하면 다음 호출에서 다시 시도한다.
export function ensureSession({ force = false } = {}) {
  if (state.ready && !force) return state.ready
  state.ready = bootstrap().catch((e) => {
    state.ready = null
    throw e
  })
  return state.ready
}

export function getSessionHeaders() {
  const headers = {}
  if (state.ownerToken) headers['X-Owner-Token'] = state.ownerToken
  if (state.sessionId) headers['X-Session-Id'] = state.sessionId
  return headers
}

export const getSessionId = () => state.sessionId

// 서버가 토큰을 거부했을 때(401) 저장된 값을 버리고 처음부터 다시 발급받게 한다
export function resetSession() {
  state.ownerToken = null
  state.sessionId = null
  state.ready = null
  remove('localStorage', OWNER_KEY)
  remove('sessionStorage', SESSION_KEY)
}
