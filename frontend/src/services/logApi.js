import { request } from './http'

// Mission Log. 목록·상세·삭제만 있다 (수정 API 없음 — F3014).

export const listSessions = (signal) => request('/api/logs', { signal })

export const getSession = (id, signal) => request(`/api/logs/${encodeURIComponent(id)}`, { signal })

export const deleteSession = (id) => request(`/api/logs/${encodeURIComponent(id)}`, { method: 'DELETE' })
