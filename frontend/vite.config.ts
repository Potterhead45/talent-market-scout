import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  envPrefix: 'SCOUT_PUBLIC_',
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy: { '/api': 'http://127.0.0.1:8000' } },
  build: { rollupOptions: { output: { manualChunks: { charts: ['recharts'] } } } },
  test: { environment: 'jsdom', setupFiles: ['tests/setup.ts'], exclude: ['**/e2e/**', '**/node_modules/**', '**/dist/**'] },
})
