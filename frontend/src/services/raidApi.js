import { request } from './http'

// 일출·날씨·도시 검색·레이드 판정. 판정 계산은 서버(judge.py)가 한다 — 화면에서 다시 계산하지 않는다.

export const judgeRaid = (payload, signal) => request('/api/raid/judge', { method: 'POST', body: payload, signal })

export const getDawn = (params, signal) => request('/api/dawn', { params, signal })

export const getWeather = (params, signal) => request('/api/weather', { params, signal })

export const getNextSunrise = (params, signal) => request('/api/sunrise/next', { params, signal })

export const searchPlaces = (q, signal) => request('/api/places', { params: { q }, signal })
