import { execFileSync } from "node:child_process";

import { E2E } from "../playwright.config";

/** Fresh schema + demo shop + GST rates in the e2e database before every run. */
export default function globalSetup() {
  const env = { ...process.env, DATABASE_URL: E2E.databaseUrl, LLM_PROVIDER: "none" };
  const run = (...args: string[]) => execFileSync(E2E.python, args, { cwd: E2E.apiDir, env, stdio: "inherit" });
  run("-m", "alembic", "upgrade", "head");
  run("-m", "app.seed.gst_rates");
  run("-m", "app.seed.demo", "--reset");
}
