import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end flows in a real browser against the dev server. The API is
 * stubbed per test with page.route, so the flows are deterministic and need
 * no database or language model. Runs in Playwright's headless Chromium
 * (`npx playwright install chromium --only-shell`).
 */
export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: "http://localhost:5174",
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: {
    command: "npx vite --port 5174 --strictPort",
    url: "http://localhost:5174",
    reuseExistingServer: !process.env.CI,
  },
});
