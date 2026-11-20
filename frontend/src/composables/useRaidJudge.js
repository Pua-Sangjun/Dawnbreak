import { getCurrentInstance, onUnmounted, ref, watch } from 'vue'
import { judgeRaid } from '../services/raidApi'

// 입력(에피소드·지역·좌표·날짜·시작 시각)이 바뀔 때마다 서버에 판정을 다시 요청한다.
// - 입력이 연달아 바뀌면 마지막 입력만 보낸다 (debounce)
// - 이전 요청이 아직 진행 중이면 취소하고, 늦게 도착한 옛 응답은 버린다
// - lat/lon 이 있으면 함께 보내 서버가 도시를 다시 찾지 않게 한다
export function useRaidJudge({ episodes, area, date, start, lat = ref(null), lon = ref(null) }, { delay = 300, immediate = false } = {}) {
  const result = ref(null)
  const error = ref(null)
  const loading = ref(false)

  let timer = null
  let controller = null
  let seq = 0

  async function run() {
    controller?.abort()
    const mine = ++seq

    // 판정할 입력이 없으면 요청하지 않고 이전 결과를 지운다 (옛 판정이 화면에 남지 않게)
    if (!episodes.value.length || !area.value || !date.value) {
      result.value = null
      error.value = null
      loading.value = false
      return
    }

    controller = new AbortController()
    loading.value = true
    try {
      const data = await judgeRaid(
        {
          episodes: episodes.value.map(({ season, number, name, runtime }) => ({ season, number, name, runtime })),
          area: area.value,
          lat: lat.value ?? null,
          lon: lon.value ?? null,
          date: date.value,
          start: start.value || null,
        },
        controller.signal,
      )
      if (mine !== seq) return
      result.value = data
      error.value = null
    } catch (e) {
      if (e.name === 'AbortError' || mine !== seq) return
      result.value = null // 실패한 입력에 대해 이전 판정을 남겨 두지 않는다
      error.value = e
    } finally {
      if (mine === seq) loading.value = false
    }
  }

  const stop = watch(
    [episodes, area, date, start, lat, lon],
    () => {
      clearTimeout(timer)
      timer = setTimeout(run, delay)
    },
    { deep: true },
  )
  if (immediate) timer = setTimeout(run, 0)

  const dispose = () => {
    stop()
    clearTimeout(timer)
    controller?.abort()
  }
  if (getCurrentInstance()) onUnmounted(dispose)

  return { result, error, loading, refresh: run, dispose }
}
