<script setup>
// 알파가 없는 PNG/WebP 일러스트를 어두운 패널 위에 자연스럽게 얹는다.
// - 왼쪽 가장자리를 잘라 에셋의 크롭 흔적(세로선)을 숨긴다
// - screen 블렌드로 검은 배경을 투명처럼 처리하고, 가장자리를 마스크로 부드럽게 지운다
// blend 와 mask 는 반드시 같은 요소(img)에 둔다. 부모에 mask 를 두면 블렌드가 격리되어 배경이 안 지워진다.
defineProps({
  src: { type: String, required: true },
  alt: { type: String, default: '' },
  blend: { type: Boolean, default: true },
})
</script>

<template>
  <div class="art">
    <img :class="{ 'art__img--blend': blend }" :src="src" :alt="alt" />
  </div>
</template>

<style scoped>
.art { overflow: hidden; }
.art img { display: block; width: calc(100% + 14px); max-width: none; margin-left: -14px; }
.art__img--blend {
  mix-blend-mode: screen;
  mask-image: radial-gradient(ellipse closest-side at center, #000 55%, transparent 100%);
}
</style>
