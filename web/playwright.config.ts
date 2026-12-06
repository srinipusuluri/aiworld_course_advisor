import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'e2e',
  timeout: 30_000,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: 'http://127.0.0.1:4173', viewport: { width: 1280, height: 800 } },
  webServer: [
    { command: 'node mock/server.mjs', url: 'http://127.0.0.1:8787/healthz', reuseExistingServer: false },
    { command: 'npx vite build --outDir dist-e2e && npx vite preview --outDir dist-e2e --host 127.0.0.1 --port 4173', url: 'http://127.0.0.1:4173', reuseExistingServer: false, timeout: 120_000,
      env: { VITE_API_BASE: 'http://127.0.0.1:8787' } },
  ],
});
