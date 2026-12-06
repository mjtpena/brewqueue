// Barista board benchmark: 40 open orders, 4x CPU throttling, a 10 s window
// with one "Mark ready" click in the middle. Runs each mode BQ_PERF_RUNS
// times (default 5) and reports the median and range of every metric,
// because a single run of a timing benchmark is an anecdote.
import { chromium } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const BASE_URL =
  process.env.BQ_WEB_URL || `http://127.0.0.1:${process.env.BQ_WEB_PORT || "5173"}`;
const OUT_DIR = process.env.BQ_PERF_OUT || path.resolve(process.cwd(), "perf-out");
const RUNS = Number.parseInt(process.env.BQ_PERF_RUNS || "5", 10);
// 16.7 ms is one frame at 60 Hz; 33 ms means at least one frame was dropped.
const JANK_MS = 33.3;
fs.mkdirSync(OUT_DIR, { recursive: true });

async function measureOnce(browser, naivePoll) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();

  const res = await page.request.post(`${BASE_URL}/api/test/seed`, {
    data: { cafe: "two-shots", openOrders: 40 },
  });
  if (!res.ok()) {
    throw new Error(`Seed failed: ${res.status()}`);
  }

  const cdp = await context.newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });

  const url = naivePoll ? `${BASE_URL}/board?naivePoll=1` : `${BASE_URL}/board`;
  await page.goto(url);
  await page.getByTestId("order-card").nth(39).waitFor({ state: "visible" });

  // Reset counters after the initial mount, then sample every animation
  // frame for the whole window (5 s idle polling, the click, 5 s after).
  await page.evaluate(() => {
    window.__BQ_PERF__ = { listRenders: 0, cardRenders: 0 };
    window.__BQ_FRAMES__ = [];
    window.__BQ_SAMPLING__ = true;
    let last = performance.now();
    function tick(now) {
      window.__BQ_FRAMES__.push(now - last);
      last = now;
      if (window.__BQ_SAMPLING__) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  });

  await page.waitForTimeout(5000);
  const card18 = page.getByTestId("order-card").filter({ hasText: "Order #18" });
  const t0 = Date.now();
  await card18.getByRole("button", { name: "Mark ready" }).click();
  await page.waitForFunction(
    () => {
      const cards = Array.from(document.querySelectorAll('[data-testid="order-card"]'));
      const target = cards.find((el) => el.textContent?.includes("Order #18"));
      return target?.getAttribute("data-status") === "ready";
    },
    { timeout: 5000 }
  );
  const clickLatencyMs = Date.now() - t0;
  await page.waitForTimeout(5000);

  const metrics = await page.evaluate((jankMs) => {
    window.__BQ_SAMPLING__ = false;
    const frames = window.__BQ_FRAMES__ || [];
    const pct = (limit) =>
      frames.length > 0 ? (frames.filter((f) => f > limit).length / frames.length) * 100 : 0;
    const avg = frames.length > 0 ? frames.reduce((a, b) => a + b, 0) / frames.length : 0;
    return {
      listRenders: window.__BQ_PERF__?.listRenders ?? 0,
      cardRenders: window.__BQ_PERF__?.cardRenders ?? 0,
      avgFrameMs: Number(avg.toFixed(1)),
      maxFrameMs: Number((frames.length > 0 ? Math.max(...frames) : 0).toFixed(1)),
      over16Pct: Number(pct(16.7).toFixed(1)),
      over33Pct: Number(pct(jankMs).toFixed(1)),
      frameSamples: frames.length,
    };
  }, JANK_MS);

  await context.close();
  return { clickLatencyMs, ...metrics };
}

function summarize(runs) {
  const summary = {};
  for (const key of Object.keys(runs[0])) {
    const values = runs.map((r) => r[key]).sort((a, b) => a - b);
    const mid = Math.floor(values.length / 2);
    const median =
      values.length % 2 ? values[mid] : Number(((values[mid - 1] + values[mid]) / 2).toFixed(1));
    summary[key] = { median, min: values[0], max: values[values.length - 1] };
  }
  return summary;
}

const browser = await chromium.launch();
const results = { before: [], after: [] };
for (let i = 0; i < RUNS; i += 1) {
  // Alternate the order so neither mode always runs on a cold server.
  const order = i % 2 === 0 ? ["before", "after"] : ["after", "before"];
  for (const mode of order) {
    const run = await measureOnce(browser, mode === "before");
    results[mode].push(run);
    console.log(`run ${i + 1}/${RUNS} ${mode}: ${JSON.stringify(run)}`);
  }
}
const browserVersion = browser.version();
await browser.close();

const setup = {
  openOrders: 40,
  cpuThrottlingRate: 4,
  windowMs: 10000,
  jankThresholdMs: JANK_MS,
  runsPerMode: RUNS,
  browser: `chromium ${browserVersion}`,
  node: process.version,
  platform: `${os.platform()} ${os.arch()}, ${os.cpus().length} CPUs`,
  measuredAt: new Date().toISOString(),
};
for (const mode of ["before", "after"]) {
  const payload = {
    mode,
    naivePoll: mode === "before",
    ...setup,
    summary: summarize(results[mode]),
    runs: results[mode],
  };
  fs.writeFileSync(path.join(OUT_DIR, `${mode}.json`), JSON.stringify(payload, null, 2));
  console.log(`${mode.toUpperCase()} (median [min-max] of ${RUNS} runs):`);
  for (const [key, s] of Object.entries(payload.summary)) {
    console.log(`  ${key}: ${s.median} [${s.min}-${s.max}]`);
  }
}
