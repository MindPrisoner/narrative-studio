import { defineConfig } from '@playwright/test'

export default defineConfig({
  use: {
    baseURL: process.env.STUDIO_TEST_URL || 'http://127.0.0.1:8000',
    launchOptions: { executablePath: process.env.STUDIO_CHROME },
  },
  timeout: 30000,
  retries: 0,
})
