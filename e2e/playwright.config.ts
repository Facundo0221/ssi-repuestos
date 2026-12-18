import { defineConfig } from '@playwright/test';

export default defineConfig({
  timeout: 30_000,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: { trace: 'retain-on-failure' },
  projects: [
    {
      name: 'legacy',
      testDir: './tests',
      use: { baseURL: process.env.E2E_LEGACY_URL || 'http://frontend-legacy' },
    },
    {
      name: 'new',
      testDir: './tests-new',
      use: { baseURL: process.env.E2E_NEW_URL || 'http://frontend-new' },
    },
  ],
});
