import { request } from './http'

// System Monitor 집계 (서버가 api.request 이벤트를 집계한 실측값)
export const getMonitorSummary = (hours, signal) => request('/api/monitor/summary', { params: { hours }, signal })
