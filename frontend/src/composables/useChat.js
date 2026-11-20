import { computed, onUnmounted, ref } from 'vue'
import * as api from '../services/chatApi'
import { ApiError } from '../services/http'

export const TERMINAL = ['completed', 'needs_input', 'failed', 'cancelled', 'timeout']
export const POLL_MS = 400
const MAX_POLL_ERRORS = 3 // 연속으로 이만큼 실패하면 멈추고 사용자에게 알린다

// Commander Console 상태. 진행 표시는 서버가 돌려주는 run.steps 그대로이고, 시간으로 흉내 내지 않는다.
export function useChat() {
  const messages = ref([])
  const run = ref(null) // 가장 최근 실행의 서버 상태 (진행 중이거나 방금 끝난 것)
  const context = ref({}) // 서버가 기억하는 확정 조건 (재시작 뒤에도 남아 있다)
  const busy = ref(false)
  const loading = ref(true)
  const error = ref(null)

  let activeId = null
  let lastText = ''
  let timer = null
  let alive = true
  let localSeq = 0
  let pollErrors = 0
  let sendSeq = 0 // 전송할 때마다 늘려서, 서버 응답을 기다리던 '대화 지우기'가 그 사이에 시작된 새 요청을 지우지 않게 한다
  let resuming = false // 재시도 버튼으로 '이미 시작된 실행'을 이어서 보는 중인가

  const running = computed(() => busy.value)

  function stopTimer() {
    clearTimeout(timer)
    timer = null
  }

  async function refreshHistory() {
    const data = await api.getHistory()
    if (!alive) return
    messages.value = data.messages
    context.value = data.context ?? {}
    return data
  }

  async function loadHistory() {
    loading.value = true
    try {
      const data = await refreshHistory()
      if (data?.active_run) follow(data.active_run) // 화면을 떠났다 돌아와도 진행 중인 실행을 이어서 본다
    } catch (e) {
      if (alive) error.value = e
    } finally {
      if (alive) loading.value = false
    }
  }

  function follow(runId) {
    activeId = runId
    busy.value = true
    pollErrors = 0
    poll()
  }

  async function poll() {
    stopTimer()
    if (!alive || !activeId) return
    try {
      const snapshot = await api.getRun(activeId)
      if (!alive) return
      pollErrors = 0
      resuming = false
      run.value = snapshot
      if (TERMINAL.includes(snapshot.status)) {
        activeId = null
        try {
          await refreshHistory()
        } catch (e) {
          if (alive) error.value = e
        }
        if (alive) busy.value = false
        return
      }
      timer = setTimeout(poll, POLL_MS)
    } catch (e) {
      if (!alive) return
      if (e.status === 404) {
        // 서버가 재시작되어 실행 기록이 사라진 경우
        activeId = null
        busy.value = false
        if (resuming && lastText) {
          // 이어 보려던 실행이 서버에서 사라졌다. 사용자가 '다시 시도'를 눌렀으니 같은 요청을 한 번 다시 보낸다 (두 번 누르게 하지 않는다)
          resuming = false
          messages.value = messages.value.filter((m) => !m.local)
          error.value = null
          await send(lastText)
          return
        }
        error.value = new ApiError(404, 'RUN_LOST', '서버가 다시 시작되어 이전 요청이 사라졌어요. 다시 시도를 누르면 같은 요청을 다시 보냅니다.')
        return
      }
      pollErrors += 1
      if (pollErrors >= MAX_POLL_ERRORS) {
        busy.value = false
        error.value = e // activeId 는 남겨 두어 retry 로 이어서 볼 수 있다
        return
      }
      timer = setTimeout(poll, POLL_MS * 2)
    }
  }

  async function send(text) {
    const message = text.trim()
    if (!message || busy.value) return false
    error.value = null
    sendSeq += 1
    lastText = message
    run.value = null
    messages.value = [...messages.value, { id: `local-${++localSeq}`, role: 'user', text: message, kind: 'user', card: null, local: true }]
    busy.value = true
    try {
      const { run_id } = await api.sendMessage(message)
      if (alive) follow(run_id)
      return true
    } catch (e) {
      if (!alive) return false
      busy.value = false
      error.value = e
      messages.value = messages.value.map((m) => (m.local ? { ...m, failed: true } : m))
      return false
    }
  }

  // 오류 뒤 다시 시도: 이미 시작된 실행을 보던 중이면 이어서 보고, 전송에 실패했다면 같은 메시지를 다시 보낸다
  async function retry() {
    if (busy.value) return
    if (activeId) {
      error.value = null
      busy.value = true
      resuming = true
      follow(activeId)
      return
    }
    if (error.value && !lastText) {
      error.value = null
      await loadHistory()
      return
    }
    messages.value = messages.value.filter((m) => !m.failed)
    await send(lastText)
  }

  async function cancel() {
    if (!activeId) return
    try {
      await api.cancelRun(activeId)
    } catch (e) {
      if (alive) error.value = e
    }
  }

  async function clear() {
    if (busy.value) return
    const seq = sendSeq
    try {
      await api.clearHistory()
      if (seq !== sendSeq) return // 기다리는 사이 새 요청이 시작됐다: 화면의 새 대화는 그대로 둔다 (서버 기록은 이미 지워졌다)
      messages.value = []
      context.value = {}
      run.value = null
      error.value = null
      lastText = ''
    } catch (e) {
      if (alive) error.value = e
    }
  }

  onUnmounted(() => {
    alive = false
    stopTimer()
  })

  return { messages, run, context, busy, running, loading, error, loadHistory, send, retry, cancel, clear }
}
