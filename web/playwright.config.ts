import { defineConfig, devices } from "@playwright/test";

const apiPort = (process.env.E2E_API_PORT ??= "8110");
const webPort = (process.env.E2E_WEB_PORT ??= "3110");
const origin = `http://localhost:${webPort}`;

if (!process.env.DATABASE_URL) throw new Error("Run the browser tests with `make test-web`.");

/** The real stack: built web app, real API, real Postgres. Nothing is mocked. */
export default defineConfig({
  testDir: "./e2e",
  outputDir: "./test-results",
  fullyParallel: true,
  workers: process.env.CI ? 2 : 1,
  // A test that only sometimes passes is a bug, so there are no retries.
  retries: 0,
  forbidOnly: !!process.env.CI,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: {
    baseURL: origin,
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
  },
  projects: [{ name: "chromium" }],
  webServer: [
    {
      command: "../scripts/e2e-backend.sh",
      url: `http://127.0.0.1:${apiPort}/readyz`,
      gracefulShutdown: { signal: "SIGTERM", timeout: 5000 },
      timeout: 60_000,
    },
    {
      command: `npx next build && npx next start --hostname 127.0.0.1 --port ${webPort}`,
      url: origin,
      env: {
        NEXT_DIST_DIR: ".next-e2e",
        API_INTERNAL_URL: `http://127.0.0.1:${apiPort}`,
        NEXT_TELEMETRY_DISABLED: "1",
      },
      timeout: 180_000,
    },
  ],
});
