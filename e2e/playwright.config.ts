import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  timeout: 30_000,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'python3 -m http.server 5173 --directory ../frontend',
    port: 5173,
    reuseExistingServer: !process.env.CI,
    timeout: 10_000,
  },
});
