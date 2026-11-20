import { defineConfig } from 'vitest/config'

// 실제 백엔드(기본 http://127.0.0.1:8000)와 외부 API 를 쓰는 통합 테스트. 모킹 테스트와 분리되어 있다.
//   1) DAWNBREAK_DB=<임시 파일> 로 백엔드를 띄운다 (실제 data/dawnbreak.db 를 쓰지 않는다)
//   2) npm run test:live
export default defineConfig({
  test: {
    environment: 'jsdom',
    include: ['tests/live/**/*.test.js'],
    testTimeout: 30000,
  },
})
