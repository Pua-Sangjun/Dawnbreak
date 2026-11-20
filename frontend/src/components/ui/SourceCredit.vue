<script setup>
// 외부 데이터 출처 표기. 약관이 '데이터를 보여 주는 곳 옆'에 표기를 요구해서(Open-Meteo 링크, OSM 저작자 표시 + ODbL) 화면 단위로 붙인다.
// source: weather(Open-Meteo, CC BY 4.0) | place(OpenStreetMap 기반 Photon, ODbL)
defineProps({ source: { type: String, required: true, validator: (v) => ['weather', 'place'].includes(v) } })
</script>

<template>
  <p v-if="source === 'weather'" class="credit" data-credit="open-meteo">
    <a href="https://open-meteo.com/" target="_blank" rel="noopener noreferrer">Weather data by Open-Meteo.com</a>
    (<a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>)
  </p>
  <p v-else class="credit" data-credit="osm">
    도시 데이터 ©
    <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>,
    <a href="https://opendatacommons.org/licenses/odbl/1-0/" target="_blank" rel="noopener noreferrer">ODbL</a>
    · <a href="https://photon.komoot.io" target="_blank" rel="noopener noreferrer">Photon</a>
  </p>
</template>

<style scoped>
.credit { margin: var(--s2) 0 0; font-size: 12px; line-height: 1.5; color: var(--text-faint); overflow-wrap: anywhere; }
.credit a { color: var(--text-dim); text-decoration: underline; text-underline-offset: 2px; border-radius: 2px; }
.credit a:hover { color: var(--cyan); }
.credit a:focus-visible { outline: 2px solid var(--cyan); outline-offset: 2px; }
</style>
