import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

const apiPort = process.env.BQ_API_PORT ?? "8000";
const webPort = Number(process.env.BQ_WEB_PORT ?? "5173");

// Local development stands in for a staff login: the proxy signs /api calls
// as the owner. It uses BQ_OWNER_TOKEN, or the public dev token (the same
// one api/auth.py accepts) only when BQ_ENV is dev or test. Otherwise it adds
// nothing and the API refuses every change (fails closed).
const DEV_OWNER_TOKEN = "dev-owner-token";
const bqEnv = process.env.BQ_ENV ?? "";
const staffToken =
  process.env.BQ_OWNER_TOKEN ||
  (bqEnv === "dev" || bqEnv === "test" ? DEV_OWNER_TOKEN : "");

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@features": path.resolve(__dirname, "src/features"),
    },
  },
  // Pre-bundle React up front so the dev server never discovers it on the
  // first page load and force-reloads mid-navigation (a cold-start flake).
  optimizeDeps: {
    include: ["react", "react-dom", "react-dom/client", "react/jsx-dev-runtime"],
  },
  server: {
    port: webPort,
    strictPort: true,
    warmup: { clientFiles: ["./src/main.tsx"] },
    proxy: {
      "/api": {
        target: `http://127.0.0.1:${apiPort}`,
        changeOrigin: true,
        headers: staffToken ? { Authorization: `Bearer ${staffToken}` } : {},
      },
    },
  },
});
