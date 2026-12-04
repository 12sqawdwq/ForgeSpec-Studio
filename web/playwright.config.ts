import { defineConfig, devices } from "@playwright/test";

const PORT = 5317;
// Set to a running harness (with its geometry service) to run e2e/harness.spec.ts against it instead of the mock.
const HARNESS = process.env.FORGESPEC_E2E_HARNESS_URL;
const studio = process.env.FORGESPEC_E2E_STUDIO === "1";

export default defineConfig({
  testDir: "e2e",
  ...(studio ? { testMatch: "studio.spec.ts" } : HARNESS ? { testMatch: "harness.spec.ts" } : { testIgnore: ["harness.spec.ts", "studio.spec.ts"] }),
  timeout: 60_000,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: {
    // The in-process mock, sped up so the loop finishes in a few seconds, or a proxy to HARNESS.
    command: `pnpm exec vite --port ${PORT} --strictPort --bypass-lock`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: HARNESS ? { FORGESPEC_MOCK: "0", FORGESPEC_HARNESS_URL: HARNESS } : { FORGESPEC_MOCK: "1", FORGESPEC_MOCK_SPEED: "0.15" },
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
