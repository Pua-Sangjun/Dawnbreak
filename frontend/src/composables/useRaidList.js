import { onUnmounted, ref } from 'vue'
import { listRaids } from '../services/raidStoreApi'

// 저장된 Raid 목록 (지휘 센터와 Raids 화면이 같이 쓴다). 화면이 사라지면 진행 중인 요청을 취소한다.
export function useRaidList() {
  const raids = ref([])
  const loading = ref(true)
  const error = ref(null)

  let controller = null
  let seq = 0

  async function load() {
    controller?.abort()
    controller = new AbortController()
    const mine = ++seq
    loading.value = true
    try {
      const data = await listRaids(controller.signal)
      if (mine !== seq) return
      raids.value = data
      error.value = null
    } catch (e) {
      if (e.name === 'AbortError' || mine !== seq) return
      error.value = e
    } finally {
      if (mine === seq) loading.value = false
    }
  }

  onUnmounted(() => controller?.abort())
  return { raids, loading, error, load }
}
