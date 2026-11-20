import { onBeforeUnmount, onMounted } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { useRaidDraft } from './useRaidDraft'

// Raid 초안을 다루는 화면(Setup, Analysis)이 쓴다.
//  - 메뉴 이동·뒤로 가기: 수정 중인 변경이 있으면 확인하고, 허용하면 수정 초안을 버린다 (guardLeave)
//  - 같은 화면에서 다른 Raid 로 바뀔 때(?raid=ID): 변경이 있으면 확인
//  - 새로고침·탭 닫기: 저장하지 않은 작업이 있으면 브라우저의 기본 경고를 띄운다
export function useLeaveProtection() {
  const { draft, hasUnsavedWork, guardLeave, confirmDiscard } = useRaidDraft()

  onBeforeRouteLeave((to) => guardLeave(to.path))
  onBeforeRouteUpdate((to) => {
    const target = to.query.raid ? Number(to.query.raid) : null
    if (target === draft.raidId) return true
    return confirmDiscard()
  })

  const warn = (event) => {
    if (!hasUnsavedWork.value) return
    event.preventDefault()
    event.returnValue = '' // 일부 브라우저는 이 값이 있어야 경고를 띄운다
  }
  onMounted(() => window.addEventListener('beforeunload', warn))
  onBeforeUnmount(() => window.removeEventListener('beforeunload', warn))
}
