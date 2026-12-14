import { defineConfig } from '@playwright/test'
import { resolve } from 'node:path'

const windows = process.platform === 'win32'
const python = windows ? '.venv\\Scripts\\python.exe' : '.venv/bin/python'

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  timeout: 45_000,
  use: {
    baseURL: 'http://127.0.0.1:5173',
    channel: windows ? 'msedge' : undefined,
    viewport: { width: 1440, height: 1000 },
  },
  webServer: [
    {
      command: `${python} -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers`,
      cwd: resolve('..'),
      url: 'http://127.0.0.1:8000/api/health',
      timeout: 60_000,
      env: { WEB_LIVE_ENABLED: 'false' },
    },
    { command: 'npm run dev', url: 'http://127.0.0.1:5173', timeout: 60_000 },
  ],
})
