import { defineConfig } from "@playwright/test";

const webPort = process.env.BQ_WEB_PORT ?? "5173";
const apiPort = process.env.BQ_API_PORT ?? "8000";
const python = process.env.BQ_PYTHON ?? (process.platform === "win32" ? "python" : "python3");

// scripts/verify.py starts (and health-checks) its own servers and sets
// BQ_E2E_SERVERS=external. A bare `npm run test:e2e` starts both servers
// here instead, on a separate database, and fails if a port is already taken.
const startServers = process.env.BQ_E2E_SERVERS !== "external";
const serverEnv = {
  BQ_ENV: "test",
  BQ_DB_PATH: "brewqueue.e2e.db",
  BQ_API_PORT: apiPort,
  BQ_WEB_PORT: webPort,
};

export default defineConfig({
  testDir: "./tests/e2e",
  workers: 1,
  timeout: 30_000,
  retries: 0,
  use: {
    baseURL: `http://127.0.0.1:${webPort}`,
    trace: "on",
    screenshot: "only-on-failure",
  },
  webServer: startServers
    ? [
        {
          command: `${python} -m uvicorn api.main:app --host 127.0.0.1 --port ${apiPort}`,
          cwd: "..",
          url: `http://127.0.0.1:${apiPort}/api/health`,
          env: serverEnv,
          reuseExistingServer: false,
          timeout: 30_000,
        },
        {
          command: `node node_modules/vite/bin/vite.js --host 127.0.0.1 --port ${webPort} --strictPort`,
          url: `http://127.0.0.1:${webPort}/`,
          env: serverEnv,
          reuseExistingServer: false,
          timeout: 30_000,
        },
      ]
    : undefined,
});
