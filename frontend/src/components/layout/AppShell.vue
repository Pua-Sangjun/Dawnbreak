<script setup>
import { useRoute } from 'vue-router'
import BackgroundLayer from './BackgroundLayer.vue'
import AppSidebar from './AppSidebar.vue'
import AppHeader from './AppHeader.vue'

const route = useRoute()
</script>

<template>
  <BackgroundLayer :variant="route.meta.bg || 'main'" />
  <a class="skip" href="#main">본문으로 건너뛰기</a>
  <div class="shell">
    <AppSidebar />
    <div class="shell__body">
      <AppHeader />
      <main id="main" class="shell__main" tabindex="-1">
        <RouterView />
      </main>
      <footer class="shell__foot">
        데이터 출처:
        <a href="https://www.tvmaze.com" target="_blank" rel="noopener noreferrer">TVmaze</a> (CC BY-SA) ·
        <a href="https://sunrise-sunset.org" target="_blank" rel="noopener noreferrer">Sunrise-Sunset.org</a> ·
        <a href="https://open-meteo.com" target="_blank" rel="noopener noreferrer">Open-Meteo</a> (CC BY 4.0) ·
        도시 검색 <a href="https://photon.komoot.io" target="_blank" rel="noopener noreferrer">Photon</a>
        (© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap contributors</a>,
        <a href="https://opendatacommons.org/licenses/odbl/1-0/" target="_blank" rel="noopener noreferrer">ODbL</a>)
      </footer>
    </div>
  </div>
</template>

<style scoped>
.shell { display: grid; grid-template-columns: var(--sidebar-w) minmax(0, 1fr); min-height: 100dvh; }
.shell__body { display: flex; flex-direction: column; min-width: 0; }
.shell__main { flex: 1; padding: var(--s6); outline: none; }
.shell__foot { padding: var(--s4) var(--s6); border-top: 1px solid var(--line); font-size: 12px; color: var(--text-faint); }
.shell__foot a { color: var(--text-dim); text-decoration: underline; text-underline-offset: 2px; }
.shell__foot a:hover { color: var(--cyan); }

.skip {
  position: fixed;
  top: var(--s2);
  left: var(--s2);
  z-index: 100;
  padding: var(--s2) var(--s4);
  border-radius: var(--radius-sm);
  background: var(--cyan);
  color: var(--void);
  font-weight: 700;
  transform: translateY(-200%);
}
.skip:focus { transform: none; }

@media (max-width: 767.98px) {
  .shell { grid-template-columns: minmax(0, 1fr); }
  .shell__main { padding: var(--s4); }
  .shell__foot { padding: var(--s4); padding-bottom: calc(var(--bottom-nav-h) + var(--s5)); }
}
</style>
