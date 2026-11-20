import { reactive } from 'vue'
import { getEpisodes, getShow } from '../services/intelApi'

// 작품 → 시즌 → 에피소드 조회 상태. Intel 화면(읽기 전용)과 Raid Setup(레이드 초안)이 같이 쓴다.
// 러닝타임이 비어 있는 에피소드는 null 그대로 둔다 (값을 만들지 않는다).
export function useShowCatalog() {
  const state = reactive({
    show: null, // { id, name, image, premiered, genres, averageRuntime, url, rating, status }
    seasons: [], // [{ season, episode_count, premiere_date }]
    active: null,
    episodesBySeason: {},
    seasonError: null,
    loading: false,
    error: null,
  })
  let seq = 0

  async function openShow(summary, season = null) {
    const mine = ++seq
    Object.assign(state, {
      show: { id: summary.show_id ?? summary.id, name: summary.title ?? summary.name, image: summary.image ?? null },
      seasons: [], active: null, episodesBySeason: {}, seasonError: null, error: null, loading: true,
    })
    try {
      const d = await getShow(state.show.id)
      if (mine !== seq) return
      state.show = {
        id: d.show_id, name: d.title, image: d.image, premiered: d.premiered, genres: d.genres,
        averageRuntime: d.average_runtime, url: d.url, rating: d.rating, status: d.status,
      }
      state.seasons = d.seasons
      const first = season ?? d.seasons[0]?.season ?? null
      if (first != null) await openSeason(first)
    } catch (e) {
      if (mine === seq) state.error = e
    } finally {
      if (mine === seq) state.loading = false
    }
  }

  async function openSeason(season) {
    const mine = seq
    state.active = season
    state.seasonError = null
    if (state.episodesBySeason[season]) return
    try {
      const d = await getEpisodes(state.show.id, season)
      if (mine !== seq) return
      state.episodesBySeason[season] = d.episodes
    } catch (e) {
      if (mine !== seq) return
      // 러닝타임이 전혀 없는 시즌 등: 빈 목록으로 두고 이유만 보여 준다
      state.episodesBySeason[season] = []
      state.seasonError = e
    }
  }

  function clear() {
    seq++
    Object.assign(state, { show: null, seasons: [], active: null, episodesBySeason: {}, seasonError: null, error: null, loading: false })
  }

  return { state, openShow, openSeason, clear }
}
