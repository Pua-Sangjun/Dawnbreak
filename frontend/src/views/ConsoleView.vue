<script setup>
import { nextTick, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useChat } from '../composables/useChat'
import { useRaidDraft } from '../composables/useRaidDraft'
import SectionHeader from '../components/ui/SectionHeader.vue'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ChatMessage from '../components/chat/ChatMessage.vue'
import AgentSteps from '../components/chat/AgentSteps.vue'

const MAX = 1000
const EXAMPLES = [
  '내일 서울에서 Stranger Things 시즌 1 전체를 밤 11시에 시작하면 일출 전에 끝날까?',
  '2026-12-01 부산에서 The Office 시즌 2를 22:30에 시작하면?',
  '이번 주 토요일 도쿄에서 Dark 시즌 1, 밤 10시에 시작해도 될까?',
]

const { messages, run, context, busy, loading, error, loadHistory, send, retry, cancel, clear } = useChat()
const remembered = () => {
  const c = context.value
  return [c.show_query, c.season ? `시즌 ${c.season}` : null, c.place_query, c.date, c.start].filter(Boolean).join(' · ')
}
const router = useRouter()
const raidDraft = useRaidDraft()
const handoffError = ref(null)
const handingOff = ref(false)
const draft = ref('')
const listEl = ref(null)

onMounted(loadHistory)

// 새 메시지·진행 상태가 생기면 맨 아래로 (reduced-motion 을 존중해 즉시 이동)
watch([() => messages.value.length, () => run.value?.updated_at], async () => {
  await nextTick()
  if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
})

async function submit() {
  const text = draft.value
  if (!text.trim() || busy.value) return
  draft.value = ''
  const ok = await send(text)
  if (!ok && !draft.value) draft.value = text // 전송 실패 시 입력을 되돌려 다시 보낼 수 있게
}

// 한글 입력 조합 중(isComposing)의 Enter 는 전송하지 않는다. Shift+Enter 는 줄바꿈.
function onKey(e) {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    submit()
  }
}

const choose = (value) => send(value)

// Agent 가 만든 초안을 Raid Setup 으로 넘긴다. 기존 변경이 있으면 먼저 확인하고, 검증은 Setup 쪽 초안 상태가 다시 한다.
async function continueInSetup(handoff) {
  if (handingOff.value || busy.value) return
  handoffError.value = null
  if (!raidDraft.confirmDiscard()) return
  handingOff.value = true
  try {
    const result = await raidDraft.startFromAgent(handoff)
    if (result.ok) await router.push('/setup')
    else handoffError.value = result.reason
  } finally {
    handingOff.value = false
  }
}
</script>

<template>
  <section class="con" aria-label="Commander Console">
    <SectionHeader eyebrow="DUSK PROTOCOL" title="Commander Console" />
    <p class="con__lead">작품·도시·날짜·시작 시각을 말하면 Agent 가 Intel Database 와 일출 정보를 조회해 Raid Analysis 를 대신 진행합니다. 판정은 항상 서버의 판정 엔진이 계산합니다.</p>

    <div class="con__grid">
      <Panel title="Console" eyebrow="대화" class="con__chat">
        <LoadingIndicator v-if="loading" label="대화 기록 불러오는 중…" />
        <template v-else>
          <ol v-if="messages.length" ref="listEl" class="con__list" role="log" aria-live="polite" aria-label="대화 기록">
            <ChatMessage v-for="m in messages" :key="m.id" :message="m" :disabled="busy || handingOff" @choose="choose" @continue="continueInSetup" />
          </ol>
          <div v-else class="con__empty">
            <EmptyState title="명령을 기다리는 중" description="아래 예시를 눌러 입력하거나 직접 요청을 적어 보세요." />
            <p v-if="remembered()" class="con__ctx" role="note">이전 대화의 조건이 남아 있어요: <strong>{{ remembered() }}</strong> — 바꿀 부분만 말하면 이어서 계산합니다.</p>
            <div class="con__examples" role="group" aria-label="예시 요청">
              <button v-for="e in EXAMPLES" :key="e" type="button" class="con__ex" @click="draft = e">{{ e }}</button>
            </div>
          </div>

          <p v-if="handoffError" class="con__handoff" role="alert">Raid Setup 으로 넘기지 못했습니다. {{ handoffError }}</p>
          <ErrorState v-if="error" class="con__error" title="처리하지 못했습니다" :message="error.message" @retry="retry" />

          <form class="con__form" @submit.prevent="submit">
            <label for="con-input" class="con__label">Commander 명령</label>
            <textarea id="con-input" v-model="draft" class="con__input" rows="2" :maxlength="MAX" :disabled="busy" placeholder="예) 내일 서울에서 Stranger Things 시즌 1을 밤 11시에 시작하면?" @keydown="onKey" />
            <div class="con__bar">
              <span class="mono con__count" :class="{ 'con__count--hot': draft.length > MAX - 50 }">{{ draft.length }}/{{ MAX }}</span>
              <Button v-if="messages.length" variant="ghost" :disabled="busy" @click="clear">대화 지우기</Button>
              <Button v-if="busy" variant="danger" @click="cancel">취소</Button>
              <Button type="submit" :loading="busy" :disabled="!draft.trim()">{{ busy ? '처리 중' : '전송' }}</Button>
            </div>
          </form>
        </template>
      </Panel>

      <div class="con__side">
        <AgentSteps v-if="run" :run="run" />
        <Panel v-else title="Agent Run" eyebrow="대기" tone="violet">
          <p class="con__idle">요청을 보내면 ANALYZE → PLAN → EXECUTE → JUDGE → RESPOND 단계가 실제 진행 상태로 표시됩니다.</p>
        </Panel>
      </div>
    </div>
  </section>
</template>

<style scoped>
.con { display: grid; gap: var(--s4); }
.con__lead { margin: 0; color: var(--text-dim); max-width: 70ch; }
.con__grid { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: var(--s5); align-items: start; }
.con__chat { min-width: 0; }
.con__list { display: grid; gap: var(--s3); align-content: start; max-height: min(60vh, 640px); min-height: 220px; margin: 0 0 var(--s4); padding: 0 var(--s1) 0 0; overflow-y: auto; list-style: none; }
.con__empty { display: grid; gap: var(--s4); margin-bottom: var(--s4); }
.con__ctx { margin: 0; padding: var(--s3); border: 1px solid color-mix(in srgb, var(--violet) 45%, transparent); border-radius: var(--radius-sm); font-size: 13px; color: var(--text-dim); }
.con__ctx strong { color: var(--text); font-weight: 600; }
.con__examples { display: grid; gap: var(--s2); }
.con__ex { padding: var(--s3) var(--s4); border: 1px dashed var(--line); border-radius: var(--radius-sm); background: transparent; color: var(--text-dim); font: inherit; font-size: 13px; text-align: left; cursor: pointer; }
.con__ex:hover { border-color: var(--cyan); color: var(--text); }
.con__error { margin-bottom: var(--s4); }
.con__handoff { margin: 0 0 var(--s4); padding: var(--s3); border: 1px solid color-mix(in srgb, var(--danger) 55%, transparent); border-radius: var(--radius-sm); color: var(--danger); font-size: 13px; }
.con__form { display: grid; gap: var(--s2); }
.con__label { font-family: var(--font-mono); font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-faint); }
.con__input { width: 100%; min-height: 64px; padding: var(--s3); border: 1px solid var(--line); border-radius: var(--radius-sm); background: var(--void); color: var(--text); font: inherit; resize: vertical; }
.con__input:focus-visible { outline: 2px solid var(--cyan); outline-offset: 1px; }
.con__input:disabled { opacity: 0.6; }
.con__bar { display: flex; align-items: center; justify-content: flex-end; gap: var(--s3); flex-wrap: wrap; }
.con__count { margin-right: auto; font-size: 11px; color: var(--text-faint); }
.con__count--hot { color: var(--warning); }
.con__idle { margin: 0; color: var(--text-dim); font-size: 13px; line-height: 1.6; }

@media (max-width: 1023.98px) {
  .con__grid { grid-template-columns: minmax(0, 1fr); }
  .con__list { max-height: 52vh; }
}
</style>
