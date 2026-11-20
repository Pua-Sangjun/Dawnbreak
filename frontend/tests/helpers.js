import { createMemoryHistory, createRouter } from 'vue-router'

// 컴포넌트 테스트용 라우터: 화면 컴포넌트는 비워 두고 경로 이동과 가드만 확인한다
// components: { '/setup': RaidSetupView } 처럼 특정 경로에 실제 화면을 연결한다 (가드는 RouterView 안에서만 등록된다)
export function makeRouter(components = {}) {
  const blank = { template: '<div />' }
  return createRouter({
    history: createMemoryHistory(),
    routes: ['/', '/console', '/intel', '/setup', '/analysis', '/raids', '/logs', '/monitor'].map((path) => ({ path, component: components[path] ?? blank })),
  })
}

export const deferred = () => {
  let resolve, reject
  const promise = new Promise((res, rej) => ((resolve = res), (reject = rej)))
  return { promise, resolve, reject }
}

// 서버가 돌려주는 Raid 한 건 (Raids 목록·상세 응답과 같은 모양)
export const sampleRaid = (id = 1, overrides = {}) => ({
  id, title: `Raid ${id}`, show_id: 2993, area: 'Seoul', lat: 37.57, lon: 126.98, tz: 'Asia/Seoul', date: '2026-11-20', start: '23:00',
  episodes: [{ season: 1, number: 1, name: 'E1', runtime: 49 }, { season: 1, number: 2, name: 'E2', runtime: 56 }],
  analysis: {
    verdict: 'SUCCESS', start_at: '2026-11-20T23:00:00+09:00', finish_at: '2026-11-21T00:45:00+09:00', sunrise_at: '2026-11-21T07:17:38+09:00',
    episode_count: 2, total_runtime_min: 105, buffer_min: 392, place: { resolved_name: 'Seoul', tz: 'Asia/Seoul', lat: 37.57, lon: 126.98 },
  },
  created_at: '2026-11-20T01:00:00+00:00', updated_at: '2026-11-20T01:00:00+00:00', overlap_ids: [], overlaps: [],
  ...overrides,
})
