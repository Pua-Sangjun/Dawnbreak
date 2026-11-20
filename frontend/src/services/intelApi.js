import { request } from './http'

// Intel Database: TVMaze 작품·시즌·에피소드 (백엔드 경유)

export const searchShows = (q, signal) => request('/api/intel/shows', { params: { q }, signal })

export const getShow = (showId, signal) => request(`/api/intel/shows/${showId}`, { signal })

export const getEpisodes = (showId, season, signal) =>
  request(`/api/intel/shows/${showId}/episodes`, { params: { season }, signal })
