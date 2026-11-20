<script setup>
import { navItems } from '../../router'

// 24x24 선형 아이콘 path. 이미지(status-icons.png)는 해상도가 낮아 쓰지 않는다.
const ICONS = {
  center: ['M3 11l9-8 9 8', 'M5 10v10h14V10', 'M10 20v-6h4v6'],
  console: ['M4 5h16v11H9l-5 4z', 'M8 9h8M8 12h5'],
  intel: ['M12 4c4.4 0 8 1.1 8 2.5S16.4 9 12 9 4 7.9 4 6.5 7.6 4 12 4z', 'M4 6.5v5C4 12.9 7.6 14 12 14s8-1.1 8-2.5v-5', 'M4 11.5v5C4 17.9 7.6 19 12 19s8-1.1 8-2.5v-5'],
  setup: ['M12 5a7 7 0 1 0 0 14a7 7 0 1 0 0-14', 'M12 2v4M12 18v4M2 12h4M18 12h4'],
  analysis: ['M3 12h4l3-8 4 16 3-8h4'],
  raids: ['M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z'],
  logs: ['M4 5h16v14H4z', 'M7 9l3 3-3 3M12 15h5'],
  monitor: ['M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18', 'M12 12l5-4'],
  design: ['M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z'],
}
</script>

<template>
  <aside class="side">
    <RouterLink to="/" class="side__brand" aria-label="DAWN BREAK 홈">
      <img class="side__logo" src="/assets/logo/dawn-break-logo.svg" alt="DAWN BREAK" />
      <span class="side__mono" aria-hidden="true">DB</span>
    </RouterLink>

    <nav class="side__nav" aria-label="주 메뉴">
      <ul>
        <li v-for="item in navItems" :key="item.path" :class="{ 'side__item--desktop': item.desktopOnly }">
          <RouterLink :to="item.path" class="side__link">
            <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path v-for="d in ICONS[item.icon]" :key="d" :d="d" />
            </svg>
            <span class="side__text">
              <strong class="side__full">{{ item.label }}</strong>
              <strong class="side__short">{{ item.short }}</strong>
              <small>{{ item.sub }}</small>
            </span>
          </RouterLink>
        </li>
      </ul>
    </nav>

    <p class="side__foot mono">DUSK PROTOCOL</p>
  </aside>
</template>

<style scoped>
.side {
  position: sticky;
  top: 0;
  height: 100dvh;
  display: flex;
  flex-direction: column;
  gap: var(--s5);
  padding: var(--s5) var(--s3);
  border-right: 1px solid var(--line);
  background: color-mix(in srgb, var(--void) 82%, transparent);
  backdrop-filter: blur(10px);
}
.side__brand { display: block; padding: 0 var(--s2); }
.side__logo { width: 100%; height: auto; }
.side__mono {
  display: none;
  width: 44px;
  height: 44px;
  margin: 0 auto;
  place-items: center;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  font-family: var(--font-head);
  font-weight: 700;
  color: var(--cyan);
}

.side__nav ul { display: flex; flex-direction: column; gap: var(--s1); }
.side__link {
  display: flex;
  align-items: center;
  gap: var(--s3);
  padding: 10px var(--s3);
  border: 1px solid transparent;
  border-radius: var(--radius);
  color: var(--text-dim);
  transition: color var(--dur-fast) var(--ease), background-color var(--dur) var(--ease),
    border-color var(--dur) var(--ease);
}
.side__link:hover { color: var(--text); background: color-mix(in srgb, var(--cyan) 8%, transparent); }
.side__link.router-link-exact-active {
  color: var(--cyan);
  border-color: var(--line-strong);
  background: color-mix(in srgb, var(--cyan) 12%, transparent);
}
.side__text { display: flex; flex-direction: column; line-height: 1.25; min-width: 0; }
.side__text strong { font-family: var(--font-head); font-size: 14px; font-weight: 700; }
.side__text small { font-size: 12px; color: var(--text-faint); }
.side__short { display: none; }
.side__foot { margin-top: auto; padding: 0 var(--s3); font-size: 11px; letter-spacing: 0.16em; color: var(--text-faint); }

/* 태블릿: 아이콘 레일 */
@media (max-width: 1199.98px) {
  .side { padding: var(--s4) var(--s2); align-items: stretch; }
  .side__logo, .side__foot { display: none; }
  /* display:none 이면 스크린리더가 링크 이름을 읽지 못하므로 시각적으로만 숨긴다 */
  .side__text {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
    white-space: nowrap;
  }
  .side__mono { display: grid; }
  .side__link { justify-content: center; padding: 12px 0; }
}

/* 모바일: 하단 탭바 */
@media (max-width: 767.98px) {
  .side {
    position: fixed;
    inset: auto 0 0 0;
    z-index: 20;
    height: var(--bottom-nav-h);
    flex-direction: row;
    padding: 0 var(--s1);
    border-right: 0;
    border-top: 1px solid var(--line);
    padding-bottom: env(safe-area-inset-bottom);
  }
  .side__brand, .side__foot { display: none; }
  .side__nav { flex: 1; min-width: 0; }
  .side__nav ul { flex-direction: row; height: 100%; overflow-x: auto; scrollbar-width: none; }
  .side__nav li { flex: 1 0 54px; min-width: 0; } /* 항목이 8개라 좁은 폭에서는 가로로 스크롤한다 */
  .side__item--desktop { display: none; } /* 개발용 화면은 모바일 탭바에서 뺀다 (7개로 줄여 터치 영역 확보) */
  .side__link { flex-direction: column; justify-content: center; gap: 2px; height: 100%; padding: 4px 0; }
  /* 태블릿 레일에서 시각적으로 숨긴 라벨을 모바일 탭바에서는 다시 보이게 한다 */
  .side__text { position: static; width: auto; height: auto; overflow: visible; clip: auto; white-space: normal; display: flex; align-items: center; }
  .side__full, .side__text small { display: none; }
  .side__short { display: block; font-size: 10px !important; letter-spacing: 0.02em; }
}
</style>
