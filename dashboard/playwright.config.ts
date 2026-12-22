import { defineConfig, devices } from '@playwright/test'

const isCI = Boolean(process.env.CI)

function servers(backend: number, dashboard: number, option: string) {
  return [
    {
      // Its own temporary database and copies of the evals and fixtures. Needs Docker.
      command: `uv run python scripts/e2e_backend.py ${backend}${option}`,
      cwd: '../backend',
      url: `http://127.0.0.1:${backend}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: 'pnpm preview',
      url: `http://127.0.0.1:${dashboard}`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        HOST: '127.0.0.1',
        PORT: String(dashboard),
        NUXT_DEMO: String(option !== ''),
        NUXT_BACKEND_URL: `http://127.0.0.1:${backend}`,
      },
    },
  ]
}

// Runs against the real backend in mock mode and the production build of the dashboard, which
// `pnpm test:e2e` makes first. The public demo is a second set with its own database.
export default defineConfig({
  testDir: './tests/e2e',
  forbidOnly: isCI,
  retries: 0,
  reporter: isCI ? [['github'], ['list']] : 'list',
  use: { baseURL: 'http://127.0.0.1:3100', trace: 'retain-on-failure' },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] }, testIgnore: 'demo.spec.ts' },
    {
      name: 'demo',
      use: { ...devices['Desktop Chrome'], baseURL: 'http://127.0.0.1:3101' },
      testMatch: 'demo.spec.ts',
    },
  ],
  webServer: [...servers(8100, 3100, ''), ...servers(8101, 3101, ' --demo')],
})
