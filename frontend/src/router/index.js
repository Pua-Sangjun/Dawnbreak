import { createRouter, createWebHistory } from 'vue-router'

// 사이드바와 라우트가 같은 목록을 쓴다. bg 는 BackgroundLayer 변형, desktopOnly 는 모바일 탭바에서 숨길 개발용 화면.
export const navItems = [
  { path: '/', label: 'Command Center', short: 'Home', sub: '지휘 센터', icon: 'center', bg: 'main', load: () => import('../views/CommandCenterView.vue') },
  { path: '/console', label: 'Commander Console', short: 'Console', sub: '대화형 Agent', icon: 'console', bg: 'analysis', load: () => import('../views/ConsoleView.vue') },
  { path: '/intel', label: 'Intel Database', short: 'Intel', sub: '작품 정보', icon: 'intel', bg: 'analysis', load: () => import('../views/IntelView.vue') },
  { path: '/setup', label: 'Raid Setup', short: 'Setup', sub: '레이드 설정', icon: 'setup', bg: 'main', load: () => import('../views/RaidSetupView.vue') },
  { path: '/analysis', label: 'Raid Analysis', short: 'Analysis', sub: '레이드 분석', icon: 'analysis', bg: 'analysis', load: () => import('../views/RaidAnalysisView.vue') },
  { path: '/raids', label: 'Raids', short: 'Raids', sub: '저장된 레이드', icon: 'raids', bg: 'dashboard', load: () => import('../views/RaidsView.vue') },
  { path: '/logs', label: 'Mission Log', short: 'Log', sub: '미션 로그', icon: 'logs', bg: 'dashboard', load: () => import('../views/MissionLogView.vue') },
  { path: '/monitor', label: 'System Monitor', short: 'Monitor', sub: '시스템 모니터', icon: 'monitor', bg: 'analysis', load: () => import('../views/MonitorView.vue') },
  { path: '/design', label: 'Design System', short: 'Design', sub: '디자인 시스템', icon: 'design', bg: 'main', desktopOnly: true, load: () => import('../views/DesignSystemView.vue') },
]

const routes = [
  ...navItems.map((item) => ({
    path: item.path,
    component: item.load,
    meta: { title: item.label, sub: item.sub, bg: item.bg, phase: item.phase },
  })),
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export default createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})
