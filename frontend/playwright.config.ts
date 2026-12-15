import { defineConfig, devices } from "@playwright/test";

// End-to-end tests (AD-131). They start their own backend (stub runner, throwaway database) and dev server,
// so they can run on the laptop without a Claude key. First run: `npx playwright install chromium`.
const apiPort = Number(process.env.AGENTDESK_E2E_API_PORT ?? 8765);
const webPort = Number(process.env.AGENTDESK_E2E_WEB_PORT ?? 5174);

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  // In CI an HTML report is kept as well, and uploaded when the test fails (AD-143).
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${webPort}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "bash e2e/backend.sh",
      url: `http://127.0.0.1:${apiPort}/api/health`,
      env: { AGENTDESK_E2E_API_PORT: String(apiPort) },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${webPort} --strictPort`,
      url: `http://127.0.0.1:${webPort}`,
      env: { AGENTDESK_API: `http://127.0.0.1:${apiPort}` },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
