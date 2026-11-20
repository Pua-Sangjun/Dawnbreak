import { beforeEach, describe, expect, it, vi } from 'vitest'

const store = vi.hoisted(() => ({ getRaid: vi.fn() }))
const intel = vi.hoisted(() => ({ getShow: vi.fn(), getEpisodes: vi.fn() }))
vi.mock('../../src/services/raidStoreApi.js', () => store)
vi.mock('../../src/services/intelApi.js', () => intel)

import { DISCARD_MESSAGE, LEAVE_MESSAGE, episodeKey, handoffProblem, useRaidDraft } from '../../src/composables/useRaidDraft.js'

const ep = (number, runtime = 50, season = 1) => ({ season, number, name: `E${number}`, runtime })
const SEOUL = { name: 'Seoul', lat: 37.57, lon: 126.98 }

const SAVED = {
  id: 7, title: '주말 정주행', show_id: 2993, area: 'Seoul', lat: 37.57, lon: 126.98, date: '2026-11-20', start: '23:00',
  episodes: [ep(1), ep(2), { season: 1, number: 3, name: 'E3', runtime: null }], // 3화는 러닝타임을 모른다
}

let d
beforeEach(() => {
  store.getRaid.mockReset().mockResolvedValue(SAVED)
  intel.getShow.mockReset().mockResolvedValue({ show_id: 2993, title: 'Stranger Things', image: null, seasons: [{ season: 1, episode_count: 8 }, { season: 2, episode_count: 9 }] })
  intel.getEpisodes.mockReset().mockImplementation(async (id, season) => ({ episodes: [ep(1, 50, season), ep(2, 60, season), { season, number: 3, name: 'E3', runtime: null }] }))
  d = useRaidDraft()
  d.reset() // 초안은 모듈 전체에서 하나이므로 매 테스트마다 비운다
})

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))

describe('신규 모드', () => {
  it('처음에는 신규 모드이고 변경이 없다', () => {
    expect(d.mode.value).toBe('new')
    expect(d.dirty.value).toBe(false)
    expect(d.hasUnsavedWork.value).toBe(false)
    expect(d.draft.raidId).toBeNull()
  })

  it('에피소드를 고르면 변경이 있다고 보고, 다시 풀면 변경 없음으로 돌아간다', () => {
    d.toggle(ep(1))
    expect(d.dirty.value).toBe(true)
    expect(d.hasUnsavedWork.value).toBe(true)
    expect(d.selectedList.value.map(episodeKey)).toEqual(['1:1'])
    d.toggle(ep(1))
    expect(d.dirty.value).toBe(false)
  })

  it('러닝타임을 모르는 에피소드는 고를 수 없다 (값을 만들지 않는다)', () => {
    d.toggle({ season: 1, number: 3, name: 'E3', runtime: null })
    d.toggle({ season: 1, number: 4, name: 'E4', runtime: undefined })
    expect(d.selectedList.value).toEqual([])
    expect(d.dirty.value).toBe(false)
  })

  it('시즌을 넘나들어 고른 에피소드가 시즌·회차 순으로 정렬된다', () => {
    d.toggle(ep(2, 50, 2))
    d.toggle(ep(3, 50, 1))
    d.toggle(ep(1, 50, 2))
    expect(d.selectedList.value.map(episodeKey)).toEqual(['1:3', '2:1', '2:2'])
    expect(d.previewTotalMin.value).toBe(150)
  })

  it('selectSeason 은 러닝타임이 있는 회차만 전체 선택·해제한다', async () => {
    await d.startWithShow({ show_id: 2993, title: 'Stranger Things' })
    d.selectSeason(1, true)
    expect(d.selectedList.value.map((e) => e.number)).toEqual([1, 2]) // 3화(러닝타임 없음)는 제외
    d.selectSeason(1, false)
    expect(d.selectedList.value).toEqual([])
  })

  it('새 Raid 모드에서는 화면을 떠나도 초안이 남는다 (덮어쓸 대상이 없다)', () => {
    d.toggle(ep(1))
    const confirmFn = vi.fn()
    expect(d.guardLeave('/raids', confirmFn)).toBe(true)
    expect(confirmFn).not.toHaveBeenCalled()
    expect(d.selectedList.value).toHaveLength(1)
  })
})

describe('수정 모드', () => {
  it('저장된 Raid 를 불러오면 수정 모드이고 값이 복원되며 변경 없음이다', async () => {
    await d.loadRaid(7)
    expect(d.mode.value).toBe('edit')
    expect(d.draft).toMatchObject({ raidId: 7, title: '주말 정주행', date: '2026-11-20', start: '23:00', place: SEOUL })
    expect(d.selectedList.value.map((e) => e.number)).toEqual([1, 2]) // 러닝타임 없는 3화는 선택 상태로 복원하지 않는다
    expect(d.dirty.value).toBe(false)
    await flush()
    expect(d.catalogState.show.id).toBe(2993) // 작품 정보는 따로 불러온다
  })

  it('값을 바꾸면 변경이 있고, 원래대로 되돌리면 다시 변경 없음이다', async () => {
    await d.loadRaid(7)
    d.draft.start = '22:00'
    expect(d.dirty.value).toBe(true)
    expect(d.hasUnsavedWork.value).toBe(true)
    d.draft.start = '23:00'
    expect(d.dirty.value).toBe(false)
    d.draft.title = '  주말 정주행  ' // 앞뒤 공백만 다른 제목은 변경이 아니다
    expect(d.dirty.value).toBe(false)
  })

  it('저장에 성공하면 그 Raid 가 수정 대상이 되고 변경 없음이 된다 (이어서 저장하면 같은 Raid 를 수정)', async () => {
    d.toggle(ep(1))
    d.draft.place = SEOUL
    expect(d.mode.value).toBe('new')
    d.markSaved({ id: 12 })
    expect(d.draft.raidId).toBe(12)
    expect(d.mode.value).toBe('edit')
    expect(d.dirty.value).toBe(false)
    d.toggle(ep(2))
    expect(d.dirty.value).toBe(true)
  })

  it('detach: 기존 Raid 는 두고 같은 내용을 새 Raid 로 저장하려고 수정 모드에서 떨어져 나온다', async () => {
    await d.loadRaid(7)
    d.draft.start = '21:00'
    d.detach()
    expect(d.mode.value).toBe('new')
    expect(d.draft.start).toBe('21:00') // 내용은 그대로
    expect(d.selectedList.value).toHaveLength(2)
  })

  it('새 Raid 를 시작하면 수정 중이던 초안이 남지 않는다', async () => {
    await d.loadRaid(7)
    d.draft.start = '21:00'
    await d.startWithShow({ show_id: 2993, title: 'Stranger Things' })
    expect(d.mode.value).toBe('new')
    expect(d.draft.raidId).toBeNull()
    expect(d.draft.start).toBe('23:00')
    expect(d.draft.place).toBeNull()
    expect(d.selectedList.value).toEqual([])
    expect(d.draft.title).toBe('Stranger Things')
    expect(d.dirty.value).toBe(false) // 작품 이름으로 채운 기본 제목은 변경이 아니다
  })

  it('reset 은 수정 모드와 모든 값을 비운다', async () => {
    await d.loadRaid(7)
    d.reset()
    expect(d.mode.value).toBe('new')
    expect(d.draft).toMatchObject({ raidId: null, title: '', place: null, selected: {} })
    expect(d.dirty.value).toBe(false)
  })

  it('존재하지 않는 Raid 를 불러오면 오류가 나고 기존 초안은 그대로다', async () => {
    d.toggle(ep(1))
    store.getRaid.mockRejectedValueOnce(Object.assign(new Error('없음'), { code: 'NOT_FOUND' }))
    await expect(d.loadRaid(99)).rejects.toThrow('없음')
    expect(d.mode.value).toBe('new')
    expect(d.selectedList.value).toHaveLength(1)
  })
})

describe('화면 이동 규칙 (guardLeave)', () => {
  it('수정 모드에서 Setup↔Analysis 로 이동하면 초안을 유지하고 묻지 않는다', async () => {
    await d.loadRaid(7)
    d.draft.start = '22:00'
    const confirmFn = vi.fn()
    expect(d.guardLeave('/analysis', confirmFn)).toBe(true)
    expect(d.guardLeave('/setup', confirmFn)).toBe(true)
    expect(confirmFn).not.toHaveBeenCalled()
    expect(d.draft.raidId).toBe(7)
  })

  it('변경이 없는 수정 모드는 묻지 않고 떠나며, 수정 초안은 버려진다', async () => {
    await d.loadRaid(7)
    const confirmFn = vi.fn()
    expect(d.guardLeave('/raids', confirmFn)).toBe(true)
    expect(confirmFn).not.toHaveBeenCalled()
    expect(d.mode.value).toBe('new') // 그래서 이후 /setup 은 수정 상태를 이어받지 않는다
    expect(d.draft.raidId).toBeNull()
  })

  it('변경이 있으면 확인하고, 거절하면 이동을 취소하며 초안을 그대로 둔다', async () => {
    await d.loadRaid(7)
    d.draft.start = '22:00'
    const refuse = vi.fn().mockReturnValue(false)
    expect(d.guardLeave('/logs', refuse)).toBe(false)
    expect(refuse).toHaveBeenCalledWith(LEAVE_MESSAGE)
    expect(d.draft).toMatchObject({ raidId: 7, start: '22:00' })
  })

  it('변경이 있어도 승인하면 이동하고 수정 초안을 버린다', async () => {
    await d.loadRaid(7)
    d.draft.start = '22:00'
    expect(d.guardLeave('/logs', vi.fn().mockReturnValue(true))).toBe(true)
    expect(d.draft).toMatchObject({ raidId: null, start: '23:00' })
  })

  it('confirmDiscard: 변경이 없으면 묻지 않고, 있으면 묻는다', () => {
    const confirmFn = vi.fn().mockReturnValue(false)
    expect(d.confirmDiscard(confirmFn)).toBe(true)
    expect(confirmFn).not.toHaveBeenCalled()
    d.toggle(ep(1))
    expect(d.confirmDiscard(confirmFn)).toBe(false)
    expect(confirmFn).toHaveBeenCalledWith(DISCARD_MESSAGE)
  })
})

describe('작품 변경과 서버 전송 값', () => {
  it('작품을 바꾸면 에피소드 선택만 비우고 장소·날짜·시각은 유지한다', async () => {
    await d.startWithShow({ show_id: 2993, title: 'Stranger Things' })
    d.draft.place = SEOUL
    d.draft.start = '22:00'
    d.toggle(ep(1))
    await d.changeShow({ show_id: 1, title: 'Other Show' })
    expect(d.selectedList.value).toEqual([])
    expect(d.draft).toMatchObject({ place: SEOUL, start: '22:00', title: 'Other Show' })
  })

  it('payload: 좌표와 필요한 에피소드 필드만 보내고, 제목이 비면 작품 이름을 쓴다', async () => {
    await d.startWithShow({ show_id: 2993, title: 'Stranger Things' })
    d.draft.title = ''
    d.draft.place = SEOUL
    d.toggle({ ...ep(1), extra: 'x' })
    expect(d.payload()).toEqual({
      title: 'Stranger Things', show_id: 2993, area: 'Seoul', lat: 37.57, lon: 126.98, date: d.draft.date, start: '23:00',
      episodes: [{ season: 1, number: 1, name: 'E1', runtime: 50 }],
    })
  })
})

describe('Console 초안 넘겨받기 (startFromAgent)', () => {
  const good = (over = {}) => ({ show_id: 2993, title: 'Stranger Things', season: 1, episodes: [1, 2], area: 'Seoul', lat: 37.57, lon: 126.98, date: '2026-11-21', start: '23:00', ...over })

  it.each([
    ['null', null], ['작품 id 없음', good({ show_id: 'x' })], ['시즌 범위', good({ season: 0 })], ['빈 에피소드', good({ episodes: [] })],
    ['에피소드 문자열', good({ episodes: ['1'] })], ['도시 비어 있음', good({ area: ' ' })], ['좌표 범위', good({ lat: 91 })],
    ['날짜 형식', good({ date: '2026/11/21' })], ['시각 형식', good({ start: '25:00' })],
  ])('올바르지 않은 초안(%s)은 거절하고 기존 초안을 건드리지 않는다', async (_, bad) => {
    d.toggle(ep(1))
    expect(handoffProblem(bad)).toBeTruthy()
    const result = await d.startFromAgent(bad)
    expect(result.ok).toBe(false)
    expect(d.selectedList.value.map(episodeKey)).toEqual(['1:1'])
    expect(intel.getShow).not.toHaveBeenCalled()
  })

  it('성공하면 서버에서 다시 불러온 에피소드로 새 Raid 초안을 채운다', async () => {
    const result = await d.startFromAgent(good())
    expect(result).toEqual({ ok: true })
    expect(d.selectedList.value.map((e) => [e.number, e.runtime])).toEqual([[1, 50], [2, 60]])
    expect(d.draft).toMatchObject({ date: '2026-11-21', start: '23:00', raidId: null })
    expect(d.dirty.value).toBe(true)
    expect(d.payload()).toMatchObject({ show_id: 2993, area: 'Seoul', lat: 37.57, lon: 126.98 })
  })

  it('러닝타임이 없는 에피소드가 포함되면 일부만 채우지 않고 초안을 비운다', async () => {
    const result = await d.startFromAgent(good({ episodes: [1, 3] })) // 3화는 러닝타임 null
    expect(result.ok).toBe(false)
    expect(result.reason).toContain('3화')
    expect(d.selectedList.value).toEqual([])
    expect(d.place ?? d.draft.place).toBeNull()
  })

  it('작품 조회가 실패하면 실패로 처리하고 반쯤 채워진 초안을 남기지 않는다', async () => {
    intel.getShow.mockRejectedValue(new Error('boom'))
    const result = await d.startFromAgent(good())
    expect(result.ok).toBe(false)
    expect(d.draft.place).toBeNull()
    expect(d.selectedList.value).toEqual([])
  })

  it('수정 모드였어도 새 Raid 모드로 시작해 기존 Raid 를 덮어쓰지 않는다', async () => {
    await d.loadRaid(7)
    expect(d.mode.value).toBe('edit')
    await d.startFromAgent(good())
    expect(d.mode.value).toBe('new')
    expect(d.draft.raidId).toBeNull()
  })
})
