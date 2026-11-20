// 표시 전용. 서버가 준 ISO(오프셋 포함)를 '도시의 IANA 시간대'로 보여 줄 뿐이고, 판정 계산은 하지 않는다.
// 도시의 시각은 브라우저 시간대가 아니라 반드시 tz(IANA)로 포맷한다.

const fmt = (tz, options) => new Intl.DateTimeFormat('ko-KR', { timeZone: tz, hourCycle: 'h23', ...options })

export function formatTime(iso, tz) {
  if (!iso) return '--:--'
  return fmt(tz, { hour: '2-digit', minute: '2-digit' }).format(new Date(iso))
}

export function formatClock(ms, tz) {
  return fmt(tz, { hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(new Date(ms))
}

export function formatDateTime(iso, tz) {
  if (!iso) return '-'
  return fmt(tz, { month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date(iso))
}

export function formatDate(ms, tz) {
  return fmt(tz, { year: 'numeric', month: 'long', day: 'numeric', weekday: 'short' }).format(new Date(ms))
}

// 로그의 UTC 시각은 보는 사람(브라우저)의 시간대로 보여 준다
export function formatLogTime(iso) {
  return new Date(iso).toLocaleString('ko-KR', { hourCycle: 'h23', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function formatDuration(min) {
  if (min == null) return '-'
  const total = Math.abs(Math.round(min))
  const h = Math.floor(total / 60)
  return h ? `${h}시간 ${total % 60}분` : `${total}분`
}

export const toMs = (iso) => Date.parse(iso)

const pad = (n) => String(n).padStart(2, '0')
export function todayString() {
  const d = new Date()
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
