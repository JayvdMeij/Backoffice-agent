import { defineConfig, devices } from '@playwright/test'

const isCI = Boolean(process.env.CI)

// Runs against the real backend in mock mode and the production build of the dashboard.
export default defineConfig({
  testDir: './tests/e2e',
  forbidOnly: isCI,
  retries: 0,
  reporter: isCI ? [['github'], ['list']] : 'list',
  use: { baseURL: 'http://127.0.0.1:3100', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      // Its own temporary database and copies of the evals and fixtures. Needs Docker.
      command: 'uv run python scripts/e2e_backend.py 8100',
      cwd: '../backend',
      url: 'http://127.0.0.1:8100/health',
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: 'pnpm build && pnpm preview',
      url: 'http://127.0.0.1:3100',
      reuseExistingServer: false,
      timeout: 180_000,
      env: {
        HOST: '127.0.0.1',
        PORT: '3100',
        NUXT_BACKEND_URL: 'http://127.0.0.1:8100',
      },
    },
  ],
})
