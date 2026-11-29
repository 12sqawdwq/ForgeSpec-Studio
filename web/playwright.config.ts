import { defineConfig, devices } from "@playwright/test";

const PORT = 5317;

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: {
    // Always the in-process mock, sped up so the loop finishes in a few seconds.
    command: `pnpm exec vite --port ${PORT} --strictPort --bypass-lock`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: { FORGESPEC_MOCK: "1", FORGESPEC_MOCK_SPEED: "0.15" },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
