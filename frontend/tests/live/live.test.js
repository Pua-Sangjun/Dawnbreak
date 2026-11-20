// 실제 백엔드와 실제 외부 API(TVMaze·Sunrise-Sunset·Open-Meteo·Photon)를 쓰는 통합 테스트.
// 모킹 테스트와 달리 네트워크가 필요하고, 외부 API 응답에 따라 느리거나 실패할 수 있다.
//
// 실행: DAWNBREAK_DB=<임시 파일> 로 백엔드를 띄운 뒤  npm run test:live   (실제 data/dawnbreak.db 를 쓰지 않는다)
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'

const BASE = process.env.DAWNBREAK_API ?? 'http://127.0.0.1:8000'
const realFetch = globalThis.fetch
const backendUp = await realFetch(`${BASE}/api/health`).then((r) => r.ok).catch(() => false)

beforeAll(() => {
  // 앱 코드는 '/api/...' 상대 경로를 쓴다 — 테스트에서는 실제 백엔드 주소를 붙여 준다
  vi.stubGlobal('fetch', (url, init) => realFetch(typeof url === 'string' && url.startsWith('/') ? BASE + url : url, init))
})
afterAll(() => vi.unstubAllGlobals())

// 새 '브라우저'(소유자) 하나를 시뮬레이션한다: 저장소를 비우고 모듈 상태를 새로 만든다
async function browser({ keepStorage = false } = {}) {
  if (!keepStorage) {
    localStorage.clear()
    sessionStorage.clear()
  }
  vi.resetModules()
  const [session, http, raidApi, store, logs, monitor] = await Promise.all([
    import('../../src/services/session.js'), import('../../src/services/http.js'), import('../../src/services/raidApi.js'),
    import('../../src/services/raidStoreApi.js'), import('../../src/services/logApi.js'), import('../../src/services/monitorApi.js'),
  ])
  return { session, http, raidApi, store, logs, monitor }
}

// 서울 좌표에 아주 작은 오차를 더해 서버 캐시를 피한다 → 외부 API 를 실제로 호출하게 만든다
const uniqueSeoul = () => ({ lat: 37.5667 + Math.random() / 1e5, lon: 126.9783 + Math.random() / 1e5 })
const eps = (...runtimes) => runtimes.map((runtime, i) => ({ season: 1, number: i + 1, name: `E${i + 1}`, runtime }))
const judgeBody = (extra = {}) => ({ episodes: eps(49, 56, 52), area: 'Seoul', date: '2026-11-20', start: '23:00', ...uniqueSeoul(), ...extra })

describe.skipIf(!backendUp)('실제 백엔드 (임시 DB) + 실제 외부 API', () => {
  it('세션: 서버가 소유자·세션을 발급하고, 새로고침(같은 저장소)에서는 같은 세션을 이어 쓴다', async () => {
    const first = await browser()
    const issued = await first.session.ensureSession()
    expect(issued.sessionId).toMatch(/^s-[0-9a-f]{10}$/)
    expect(issued.reused).toBe(false)
    expect(localStorage.getItem('dawnbreak.owner')).toBeTruthy()

    const reloaded = await browser({ keepStorage: true })
    const again = await reloaded.session.ensureSession()
    expect(again).toEqual({ sessionId: issued.sessionId, reused: true })
  })

  it('새 탭(sessionStorage 없음)은 같은 소유자로 새 세션을 받는다', async () => {
    const tabOne = await browser()
    const first = await tabOne.session.ensureSession()
    sessionStorage.clear() // 새 탭
    const tabTwo = await browser({ keepStorage: true })
    const second = await tabTwo.session.ensureSession()
    expect(second.sessionId).not.toBe(first.sessionId)
    expect(second.reused).toBe(false)
    await tabTwo.raidApi.judgeRaid(judgeBody())
    const ids = (await tabTwo.logs.listSessions()).map((s) => s.session_id)
    expect(ids).toContain(second.sessionId) // 같은 소유자라 이 탭의 기록이 보인다
  })

  it('보호된 API 는 토큰 없이는 401 이고, 공개 API 는 토큰 없이도 동작한다', async () => {
    for (const path of ['/api/raids', '/api/logs', '/api/monitor/summary']) {
      expect((await fetch(path)).status, path).toBe(401)
    }
    expect((await fetch('/api/health')).status).toBe(200)
    expect((await fetch('/api/raids', { headers: { 'X-Owner-Token': 'forged-token' } })).status).toBe(401)
  })

  it('다른 소유자는 내 로그를 조회·삭제할 수 없고, 내 세션 id 를 도용해도 기록을 끼워 넣을 수 없다', async () => {
    const alice = await browser()
    const { sessionId } = await alice.session.ensureSession()
    await alice.raidApi.judgeRaid(judgeBody()) // 실제 Sunrise-Sunset 호출이 일어난다
    const aliceToken = localStorage.getItem('dawnbreak.owner')
    const before = (await alice.logs.getSession(sessionId)).events.length
    expect(before).toBeGreaterThan(0)

    const bob = await browser() // 저장소를 비운 다른 브라우저
    await bob.session.ensureSession()
    expect(localStorage.getItem('dawnbreak.owner')).not.toBe(aliceToken)
    expect((await bob.logs.listSessions()).map((s) => s.session_id)).not.toContain(sessionId)
    await expect(bob.logs.getSession(sessionId)).rejects.toMatchObject({ status: 404, code: 'NOT_FOUND' })
    await expect(bob.logs.deleteSession(sessionId)).rejects.toMatchObject({ status: 404 })

    // bob 이 alice 의 세션 id 를 헤더에 넣어 호출
    await fetch('/api/raid/judge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-Owner-Token': localStorage.getItem('dawnbreak.owner'), 'X-Session-Id': sessionId },
      body: JSON.stringify(judgeBody()),
    })
    localStorage.setItem('dawnbreak.owner', aliceToken)
    const aliceAgain = await browser({ keepStorage: true })
    expect((await aliceAgain.logs.getSession(sessionId)).events.length).toBe(before) // alice 의 세션은 그대로
  })

  it('Raid: 저장 → 조회 → 수정 → 삭제 (실제 일출 API 로 계산)', async () => {
    const b = await browser()
    await b.session.ensureSession()
    const body = { title: '라이브 검증', show_id: 2993, ...judgeBody({ lat: 37.5667, lon: 126.9783 }) }

    const created = await b.store.createRaid(body)
    expect(created.tz).toBe('Asia/Seoul')
    expect(created.analysis).toMatchObject({ verdict: 'SUCCESS', total_runtime_min: 157, finish_at: '2026-11-21T01:37:00+09:00' })
    expect(created.analysis.sunrise_at).toMatch(/^2026-11-21T07:1\d:\d\d\+09:00$/)
    expect(created.analysis.buffer_min).toBeGreaterThan(330)

    expect((await b.store.listRaids()).map((r) => r.id)).toContain(created.id)
    expect((await b.store.getRaid(created.id)).title).toBe('라이브 검증')

    const updated = await b.store.updateRaid(created.id, { ...body, start: '01:30', episodes: eps(49, 56, 52, 51, 53, 47, 42, 55) })
    expect(updated.id).toBe(created.id)
    expect(updated.analysis).toMatchObject({ verdict: 'FAILED', total_runtime_min: 405 }) // 서버가 다시 계산했다
    expect(updated.analysis.buffer_min).toBeLessThan(0)

    expect(await b.store.deleteRaid(created.id)).toBeNull()
    await expect(b.store.getRaid(created.id)).rejects.toMatchObject({ status: 404 })
  })

  it('겹치는 Raid 는 저장을 막지 않고 알려 준다', async () => {
    const b = await browser()
    await b.session.ensureSession()
    const base = { show_id: 2993, ...judgeBody({ lat: 37.5667, lon: 126.9783 }) }
    const first = await b.store.createRaid({ ...base, title: 'A', start: '22:00', episodes: eps(60) })
    const second = await b.store.createRaid({ ...base, title: 'B', start: '22:30', episodes: eps(60) })
    expect(second.overlaps.map((o) => o.id)).toEqual([first.id])
    expect((await b.store.listRaids()).find((r) => r.id === first.id).overlap_ids).toEqual([second.id])
    await b.store.deleteRaid(first.id)
    await b.store.deleteRaid(second.id)
  })

  it('실제 TVMaze: 작품 검색과 에피소드 러닝타임', async () => {
    const b = await browser()
    const intel = await import('../../src/services/intelApi.js')
    const found = await intel.searchShows('stranger things')
    expect(found.shows[0]).toMatchObject({ show_id: 2993, title: 'Stranger Things' })
    const season = await intel.getEpisodes(2993, 1)
    expect(season.episodes.map((e) => e.runtime)).toEqual([49, 56, 52, 51, 53, 47, 42, 55])
    await expect(intel.getShow(99999999)).rejects.toMatchObject({ status: 404, code: 'NO_RESULT' })
    expect(b).toBeTruthy()
  })

  it('System Monitor: 방금 한 실제 외부 호출이 실측값으로 집계된다', async () => {
    const b = await browser()
    await b.session.ensureSession()
    await b.raidApi.judgeRaid(judgeBody()) // 유일한 좌표라 서버 캐시를 거치지 않고 Sunrise-Sunset 을 실제로 호출한다
    const summary = await b.monitor.getMonitorSummary(24)

    expect(summary.apis.map((a) => a.source).sort()).toEqual(['open-meteo', 'photon', 'sunrise-sunset', 'tvmaze'])
    const sun = summary.apis.find((a) => a.source === 'sunrise-sunset')
    expect(sun.requests).toBeGreaterThanOrEqual(1)
    expect(sun.status_codes['200']).toBeGreaterThanOrEqual(1)
    expect(sun.avg_ms).toBeGreaterThan(0)
    expect(sun.last_success_at).toBeTruthy()
    expect(['healthy', 'degraded', 'down', 'insufficient']).toContain(sun.state)
    expect(summary.hourly).toHaveLength(24)
    expect(summary.totals.requests).toBe(summary.apis.reduce((n, a) => n + a.requests, 0))
    expect(summary.not_evaluable.map((r) => r.rule)).toEqual(['excessive_replanning', 'unplanned_tool_call'])
    expect(summary.retention).toMatchObject({ max_age_days: 30, max_events: 50000 })
    expect(JSON.stringify(summary)).not.toContain('session_id') // 집계 응답에는 세션 식별자가 없다
  })

  it('로그에는 소유자 토큰이 남지 않는다', async () => {
    const b = await browser()
    const { sessionId } = await b.session.ensureSession()
    await b.raidApi.judgeRaid(judgeBody())
    const token = localStorage.getItem('dawnbreak.owner')
    const events = await b.logs.getSession(sessionId)
    expect(JSON.stringify(events)).not.toContain(token)
  })

  it('토큰이 무효해지면(서버가 모르는 토큰) 한 번 재발급받아 요청이 복구된다', async () => {
    const b = await browser()
    await b.session.ensureSession()
    localStorage.setItem('dawnbreak.owner', 'token-the-server-does-not-know')
    const recovered = await browser({ keepStorage: true })
    await expect(recovered.store.listRaids()).resolves.toBeInstanceOf(Array)
    expect(localStorage.getItem('dawnbreak.owner')).not.toBe('token-the-server-does-not-know')
  })
})

describe.skipIf(backendUp)('백엔드가 꺼져 있음', () => {
  it('라이브 테스트를 건너뜁니다 (먼저 임시 DB 로 백엔드를 띄우세요)', () => {
    expect(backendUp).toBe(false)
  })
})
