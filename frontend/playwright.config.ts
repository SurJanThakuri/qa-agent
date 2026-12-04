import { defineConfig, devices } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));

/**
 * End-to-end tests against the real stack:
 *   demo shop (:8766) ← agent ← API (:8001, heuristic "mock" LLM, temp data dir) ← Vite dashboard (:5174)
 */
const DATA = path.resolve(HERE, "e2e/.data");
const API_PORT = 8001;
const WEB_PORT = 5174;
const DEMO_PORT = 8766;

export default defineConfig({
  testDir: "./e2e",
  timeout: 240_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
    viewport: { width: 1440, height: 900 },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      command: `uv run --project ../backend python ../demo-apps/buggy-shop-web/server.py --port ${DEMO_PORT}`,
      url: `http://127.0.0.1:${DEMO_PORT}/api/health`,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      command: `node e2e/reset-data.mjs && uv run --project ../backend uvicorn qa_agent.api.app:create_app --factory --host 127.0.0.1 --port ${API_PORT}`,
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        QA_AGENT_LLM: "heuristic",
        QA_AGENT_DATA_DIR: path.join(DATA, "data"),
        QA_AGENT_RUNS_DIR: path.join(DATA, "runs"),
        QA_AGENT_FRONTEND_DIST: path.join(DATA, "no-dist"),
        QA_DEMO_USER: "test@shop.dev",
        QA_DEMO_PASSWORD: "password123",
        ANTHROPIC_API_KEY: "",
      },
    },
    {
      command: "npx vite",
      url: `http://127.0.0.1:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { VITE_API_TARGET: `http://127.0.0.1:${API_PORT}`, VITE_PORT: String(WEB_PORT) },
    },
  ],
});
