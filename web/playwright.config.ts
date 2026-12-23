/** The browser tests in tests/e2e, against the real container. Needs Docker. */
import { defineConfig, devices } from '@playwright/test'

export default defineConfig({
  testDir: '../tests/e2e',
  testMatch: '*.spec.ts',
  globalSetup: './e2e/global-setup.ts',
  // One container at a time, so that the timings are not of a busy machine.
  workers: 1,
  // A test that fails is a failure: nothing is tried again.
  retries: 0,
  forbidOnly: !!process.env.CI,
  timeout: 180_000,
  expect: { timeout: 30_000 },
  reporter: [['list']],
  outputDir: './test-results',
  use: { actionTimeout: 30_000, trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    // The timings of 20,000 comics are taken in Chromium only.
    { name: 'firefox', use: { ...devices['Desktop Firefox'] }, grepInvert: /@scale/ },
    { name: 'webkit', use: { ...devices['Desktop Safari'] }, grepInvert: /@scale/ },
  ],
})
