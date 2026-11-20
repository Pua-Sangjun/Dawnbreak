<script setup>
import { ref, computed } from 'vue'
import Panel from '../components/ui/Panel.vue'
import Button from '../components/ui/Button.vue'
import StatusBadge from '../components/ui/StatusBadge.vue'
import Countdown from '../components/ui/Countdown.vue'
import SectionHeader from '../components/ui/SectionHeader.vue'
import LoadingIndicator from '../components/ui/LoadingIndicator.vue'
import EmptyState from '../components/ui/EmptyState.vue'
import ErrorState from '../components/ui/ErrorState.vue'
import ArtImage from '../components/ui/ArtImage.vue'

// 이 화면의 값은 모두 데모용이다 (실제 API 데이터가 아니다).
const colors = [
  { name: 'Void Black', hex: '#080D19' },
  { name: 'Deep Navy', hex: '#111C2D' },
  { name: 'Panel Blue', hex: '#1C2D43' },
  { name: 'Plasma Cyan', hex: '#55DFFF' },
  { name: 'Arcane Violet', hex: '#A78BFA' },
  { name: 'Solar Gold', hex: '#FFB454' },
  { name: 'Success', hex: '#42D6A4' },
  { name: 'Danger', hex: '#FF5C72' },
]

const statuses = ['success', 'caution', 'failed', 'info', 'idle']
const current = ref('success')
const next = () => (current.value = statuses[(statuses.indexOf(current.value) + 1) % statuses.length])

const busy = ref(false)
function fakeWork() {
  busy.value = true
  setTimeout(() => (busy.value = false), 1800)
}

const demoTarget = Date.now() + ((2 * 60 + 14) * 60 + 37) * 1000
const retries = ref(0)
const retryText = computed(() => (retries.value ? `재시도 ${retries.value}회` : ''))
</script>

<template>
  <div class="ds">
    <SectionHeader eyebrow="Tokens" title="Color & Type" description="CLAUDE.md §5 디자인 토큰" />
    <div class="grid grid--4">
      <Panel v-for="c in colors" :key="c.hex" :glow="false">
        <div class="swatch" :style="{ background: c.hex }" />
        <p class="swatch__name">{{ c.name }}</p>
        <p class="mono swatch__hex">{{ c.hex }}</p>
      </Panel>
    </div>
    <Panel title="Typography" eyebrow="Pretendard · Space Grotesk · JetBrains Mono">
      <p class="t-head">Space Grotesk — ONE NIGHT. ONE RAID.</p>
      <p>Pretendard — 해가 뜨기 전에 레이드를 끝낼 수 있을까요?</p>
      <p class="mono">JetBrains Mono — 02:14:37 · RAID_CLEARED · 05:30</p>
    </Panel>

    <SectionHeader eyebrow="Actions" title="Button & Status" />
    <div class="grid grid--2">
      <Panel title="Button" eyebrow="variants">
        <div class="row">
          <Button>Launch Raid</Button>
          <Button variant="ghost">Cancel</Button>
          <Button variant="danger">Abort</Button>
          <Button :loading="busy" @click="fakeWork">{{ busy ? 'Analyzing' : 'Loading 시험' }}</Button>
          <Button disabled>Disabled</Button>
        </div>
      </Panel>
      <Panel title="Status Badge" eyebrow="상태 전환" tone="violet">
        <div class="row">
          <StatusBadge v-for="s in statuses" :key="s" :status="s" />
        </div>
        <div class="row row--gap">
          <StatusBadge :status="current" />
          <Button variant="ghost" @click="next">상태 바꾸기</Button>
        </div>
      </Panel>
    </div>

    <SectionHeader eyebrow="Time" title="Countdown" description="DEMO — 실제 일출 시각이 아닙니다" />
    <Panel tone="gold">
      <Countdown :target="demoTarget" />
    </Panel>

    <SectionHeader eyebrow="States" title="Loading · Empty · Error" />
    <div class="grid grid--3">
      <Panel title="Loading"><LoadingIndicator label="Raid Analysis 진행 중…" /></Panel>
      <Panel title="Empty" tone="violet"><EmptyState title="저장된 Raid가 없습니다" description="Raid Setup에서 첫 Raid를 만들어 보세요." /></Panel>
      <Panel title="Error" tone="danger">
        <ErrorState message="일출 정보를 가져오지 못했습니다." @retry="retries++" />
        <p v-if="retryText" class="mono retry">{{ retryText }}</p>
      </Panel>
    </div>

    <SectionHeader eyebrow="Assets" title="Image Assets" description="저해상도 에셋 — 장식용으로만 사용" />
    <div class="grid grid--3">
      <Panel title="hud-radar.png" eyebrow="blend + mask"><ArtImage src="/assets/hud/hud-radar.png" alt="레이더 HUD" /></Panel>
      <Panel title="energy-core.png" eyebrow="blend + mask" tone="violet"><ArtImage src="/assets/objects/energy-core.png" alt="에너지 코어" /></Panel>
      <Panel title="raid-boss.webp" eyebrow="crop" tone="danger">
        <ArtImage src="/assets/characters/raid-boss.webp" alt="레이드 보스" :blend="false" />
      </Panel>
    </div>
  </div>
</template>

<style scoped>
.ds { display: flex; flex-direction: column; gap: var(--s5); max-width: 1200px; }
.ds > .sec { margin-top: var(--s4); }
.grid { display: grid; gap: var(--s4); }
.grid--2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.grid--3 { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.grid--4 { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.row { display: flex; flex-wrap: wrap; gap: var(--s3); align-items: center; }
.row--gap { margin-top: var(--s4); }

.swatch { height: 56px; border: 1px solid var(--line); border-radius: var(--radius-sm); margin-bottom: var(--s2); }
.swatch__name { font-weight: 600; font-size: 14px; }
.swatch__hex { color: var(--text-dim); font-size: 12px; }
.t-head { font-family: var(--font-head); font-size: 22px; font-weight: 700; }
.retry { margin-top: var(--s2); text-align: center; font-size: 12px; color: var(--text-faint); }

@media (max-width: 1199.98px) {
  .grid--4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .grid--3 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 767.98px) {
  .grid--2, .grid--3, .grid--4 { grid-template-columns: minmax(0, 1fr); }
  .grid--4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
