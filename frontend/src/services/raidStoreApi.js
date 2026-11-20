import { request } from './http'

// 저장된 Raid (F3015, F3016). 저장·수정 때 서버가 판정을 다시 계산해 저장한다.

export const listRaids = (signal) => request('/api/raids', { signal })

export const getRaid = (id, signal) => request(`/api/raids/${id}`, { signal })

export const createRaid = (payload) => request('/api/raids', { method: 'POST', body: payload })

export const updateRaid = (id, payload) => request(`/api/raids/${id}`, { method: 'PUT', body: payload })

export const deleteRaid = (id) => request(`/api/raids/${id}`, { method: 'DELETE' })
