<script setup>
import { computed } from 'vue'

// 배경 이미지는 최대 865px 로 해상도가 낮아 선명한 전면 배경으로 쓰지 않는다.
// 흐림 + 어두운 베일 + 천천히 움직이는 장식 레이어로만 사용한다.
const props = defineProps({
  variant: { type: String, default: 'main', validator: (v) => ['main', 'dashboard', 'analysis'].includes(v) },
})
const src = computed(() => `url(/assets/backgrounds/background-${props.variant}.webp)`)
</script>

<template>
  <div class="bg" aria-hidden="true">
    <div class="bg__img" :style="{ backgroundImage: src }" />
    <div class="bg__veil" />
    <div class="bg__grid" />
  </div>
</template>

<style scoped>
.bg { position: fixed; inset: 0; z-index: -1; overflow: hidden; background: var(--void); }

/* inset 을 음수로 두어 에셋 가장자리의 크롭 흔적이 화면 밖으로 나가게 한다 */
.bg__img {
  position: absolute;
  inset: -6%;
  background-size: cover;
  background-position: center 30%;
  filter: blur(2px) saturate(1.1);
  opacity: 0.5;
  animation: drift 60s ease-in-out infinite alternate;
  transition: opacity var(--dur) var(--ease);
}
.bg__veil {
  position: absolute;
  inset: 0;
  background:
    linear-gradient(180deg, color-mix(in srgb, var(--void) 35%, transparent) 0%, var(--void) 85%),
    radial-gradient(ellipse at 70% 0%, color-mix(in srgb, var(--violet) 14%, transparent), transparent 60%);
}
.bg__grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(var(--line) 1px, transparent 1px),
    linear-gradient(90deg, var(--line) 1px, transparent 1px);
  background-size: 64px 64px;
  opacity: 0.18;
  mask-image: radial-gradient(ellipse at 50% 30%, #000 0%, transparent 75%);
}

@keyframes drift {
  from { transform: scale(1) translate3d(0, 0, 0); }
  to { transform: scale(1.06) translate3d(-1.5%, 1%, 0); }
}
</style>
