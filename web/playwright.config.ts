import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "tests",
  use: {
    baseURL: process.env.TEST_ORIGIN || "http://127.0.0.1:8765",
    channel: process.env.BROWSER_CHANNEL,
  },
  workers: 1,
  timeout: 30000,
});
