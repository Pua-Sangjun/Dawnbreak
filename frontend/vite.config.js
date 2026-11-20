import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  // 에셋은 기존 dawnbreak/public/assets 를 옮기지 않고 그대로 쓴다
  publicDir: '../public',
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' }, // CORS 설정 없이 백엔드 호출
  },
  // 단위 테스트(모킹). 실제 백엔드를 쓰는 테스트는 vitest.live.config.js 로 따로 돌린다.
  test: {
    environment: 'jsdom',
    include: ['tests/**/*.test.js'],
    exclude: ['tests/live/**'],
    restoreMocks: true,
  },
})
