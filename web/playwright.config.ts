/**
 * End-to-end tests against a real API + production build of the web app, on their own ports and database.
 *
 *   npm run e2e
 *
 * Needs Postgres reachable at E2E_DATABASE_URL (default: the local dev Postgres on :5433, database retailfy_e2e —
 * see api/scripts/local_db.py). The database is reset and re-seeded with the demo shop before every run.
 * AI is switched off for determinism (scans go to manual review; no API quota used).
 * Browser: the installed Microsoft Edge by default (PW_CHANNEL=chrome or "" for Playwright's Chromium).
 */
import { existsSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 3002);
const API_PORT = Number(process.env.E2E_API_PORT ?? 8002);
const API_DIR = path.resolve(__dirname, "../api");
const venvPython = path.join(API_DIR, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");

export const E2E = {
  python: process.env.E2E_PYTHON ?? (existsSync(venvPython) ? venvPython : "python"),
  apiDir: API_DIR,
  databaseUrl: process.env.E2E_DATABASE_URL ?? "postgresql+pg8000://retailfy:retailfy@localhost:5433/retailfy_e2e",
  baseURL: `http://localhost:${WEB_PORT}`,
};

const apiEnv = {
  DATABASE_URL: E2E.databaseUrl,
  LLM_PROVIDER: "none",
  STORAGE_BACKEND: "local",
  UPLOAD_DIR: path.join(tmpdir(), "retailfy-e2e-uploads"),
  ALLOWED_ORIGINS: E2E.baseURL,
  ENVIRONMENT: "test",
};
const channel = process.env.PW_CHANNEL ?? "msedge";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"]],
  globalSetup: "./e2e/global-setup.ts",
  use: {
    baseURL: E2E.baseURL,
    trace: "retain-on-failure",
    channel: channel || undefined,
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Edge"], channel: channel || undefined, viewport: { width: 1440, height: 900 } } },
    {
      name: "phone",
      use: { ...devices["Pixel 7"], channel: channel || undefined },
      testIgnore: /pwa\.spec/,
    },
  ],
  webServer: [
    {
      command: `"${E2E.python}" -m uvicorn app.main:app --port ${API_PORT}`,
      cwd: API_DIR,
      env: apiEnv,
      url: `http://localhost:${API_PORT}/api/health`,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      command: `npx next build && npx next start -p ${WEB_PORT}`,
      env: { NEXT_DIST_DIR: ".next-e2e", API_INTERNAL_URL: `http://localhost:${API_PORT}`, NEXT_TELEMETRY_DISABLED: "1" },
      url: `${E2E.baseURL}/login`,
      reuseExistingServer: !process.env.CI,
      timeout: 300_000,
    },
  ],
});
