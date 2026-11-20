import { request } from './http'

// Commander Console. POST 는 실행을 시작하고 run_id 만 돌려주며, 진행 상태는 getRun 으로 읽는다 (서버가 기록한 실제 단계).
export const sendMessage = (message, signal) => request('/api/chat', { method: 'POST', body: { message }, signal })
export const getRun = (runId, signal) => request(`/api/chat/runs/${encodeURIComponent(runId)}`, { signal })
export const cancelRun = (runId) => request(`/api/chat/runs/${encodeURIComponent(runId)}`, { method: 'DELETE' })
export const getHistory = (signal) => request('/api/chat/history', { signal })
export const clearHistory = () => request('/api/chat/history', { method: 'DELETE' })
