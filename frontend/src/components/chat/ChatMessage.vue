<script setup>
import VerdictCard from '../raid/VerdictCard.vue'
import SourceCredit from '../ui/SourceCredit.vue'

// 한 메시지. 판정 카드는 서버가 계산한 judgement 를 그대로 VerdictCard 에 넘긴다 (여기서 다시 계산하지 않는다).
const props = defineProps({
  message: { type: Object, required: true },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['choose', 'continue'])

const card = () => props.message.card
const ALT_KIND = { earlier_start: '시작 시각 앞당기기', fewer_episodes: '회차 줄이기' }
const VERDICT = { SUCCESS: 'Raid Cleared', CAUTION: '여유 부족', FAILED: 'Sunrise Breach' }
const altChange = (a) => ('start' in a.changes ? `${a.changes.start} 시작` : `${a.changes.episodes[0]}~${a.changes.episodes.at(-1)}화`)
const hhmm = (iso) => iso.slice(11, 16)
</script>

<template>
  <li class="msg" :class="[`msg--${message.role}`, { 'msg--error': message.kind === 'error', 'msg--failed': message.failed }]">
    <span class="msg__who mono">{{ message.role === 'user' ? 'COMMANDER' : 'DUSK PROTOCOL' }}</span>
    <p class="msg__text">{{ message.text }}</p>
    <p v-if="message.failed" class="msg__fail" role="alert">전송하지 못했습니다.</p>

    <div v-if="card()?.type === 'verdict'" class="msg__card">
      <p class="msg__title">{{ card().title }}</p>
      <p v-if="card().schedule?.conflicts?.length && card().suitability === 'FAILED'" class="msg__hint">
        종합 판정 · 일정 충돌로 부적합
      </p>
      <VerdictCard :result="card().judgement" />
      <button v-if="card().draft" type="button" class="msg__go" :disabled="disabled" @click="emit('continue', card().draft)">Raid Setup 에서 이어서 작성</button>
      <p v-else class="msg__hint">시작 시각을 알려 주시면 Raid Setup 으로 이어갈 수 있어요.</p>

      <section v-if="card().alternatives?.items?.length" class="msg__alts" aria-label="대안 후보 (원안은 바뀌지 않았습니다)">
        <h3 class="msg__alts-title mono">대안 후보 · 원안은 그대로입니다</h3>
        <ul class="msg__alt-list">
          <li v-for="a in card().alternatives.items" :key="a.id" class="msg__alt">
            <p class="msg__alt-head"><strong>{{ ALT_KIND[a.kind] }}</strong> <span class="mono">{{ altChange(a) }}</span></p>
            <p class="msg__alt-body">{{ hhmm(a.judgement.finish_at) }} 종료 · 일출까지 {{ a.judgement.buffer_min }}분 · {{ VERDICT[a.judgement.verdict] }} <small>({{ a.label }}, judge.py 로 재판정)</small></p>
            <button type="button" class="msg__opt" :disabled="disabled" @click="emit('choose', a.apply_text)">이 대안으로 다시 계산</button>
          </li>
        </ul>
      </section>
      <SourceCredit source="place" />
      <SourceCredit v-if="card().weather" source="weather" />
    </div>

    <div v-else-if="card()?.type === 'clarify' && card().options.length" class="msg__opts" role="group" aria-label="선택지">
      <button v-for="o in card().options" :key="o.value" type="button" class="msg__opt" :disabled="disabled" @click="emit('choose', o.value)">{{ o.label }}</button>
    </div>
  </li>
</template>

<style scoped>
.msg { display: grid; gap: var(--s2); max-width: min(100%, 680px); padding: var(--s3) var(--s4); border: 1px solid var(--line); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--panel) 70%, transparent); list-style: none; }
.msg--user { justify-self: end; border-color: color-mix(in srgb, var(--cyan) 45%, transparent); background: color-mix(in srgb, var(--cyan) 9%, transparent); }
.msg--assistant { justify-self: start; }
.msg--error { border-color: color-mix(in srgb, var(--danger) 55%, transparent); }
.msg--failed { opacity: 0.75; border-style: dashed; }
.msg__who { font-size: 10px; letter-spacing: 0.14em; color: var(--text-faint); }
.msg__text { margin: 0; white-space: pre-line; overflow-wrap: anywhere; line-height: 1.55; }
.msg__fail { margin: 0; font-size: 12px; color: var(--danger); }
.msg__title { margin: 0 0 var(--s2); font-family: var(--font-head); font-weight: 700; }
.msg__card { margin-top: var(--s2); }
.msg__go { margin-top: var(--s3); min-height: 40px; padding: 0 var(--s5); border: 1px solid color-mix(in srgb, var(--cyan) 55%, transparent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--cyan) 14%, transparent); color: var(--cyan); font-family: var(--font-head); font-weight: 700; cursor: pointer; }
.msg__go:hover:not(:disabled) { border-color: var(--cyan); }
.msg__go:disabled { opacity: 0.5; cursor: not-allowed; }
.msg__hint { margin: var(--s2) 0 0; font-size: 12px; color: var(--text-faint); }
.msg__alts { margin-top: var(--s3); padding: var(--s3); border: 1px dashed color-mix(in srgb, var(--violet) 55%, transparent); border-radius: var(--radius-sm); }
.msg__alts-title { margin: 0 0 var(--s2); font-size: 11px; letter-spacing: 0.1em; color: var(--violet); }
.msg__alt-list { display: grid; gap: var(--s3); margin: 0; padding: 0; list-style: none; }
.msg__alt-head, .msg__alt-body { margin: 0 0 var(--s1); font-size: 13px; overflow-wrap: anywhere; }
.msg__alt-body small { color: var(--text-faint); }
.msg__opts { display: flex; flex-wrap: wrap; gap: var(--s2); }
.msg__opt { min-height: 36px; padding: 0 var(--s4); border: 1px solid color-mix(in srgb, var(--violet) 55%, transparent); border-radius: var(--radius-sm); background: color-mix(in srgb, var(--violet) 12%, transparent); color: var(--text); cursor: pointer; font: inherit; font-size: 13px; }
.msg__opt:hover:not(:disabled) { border-color: var(--violet); }
.msg__opt:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
