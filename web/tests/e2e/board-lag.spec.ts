import { test, expect } from "@playwright/test";

test("board handles 40 open orders within latency budget", async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("pageerror", (err) => errors.push(err.message));

  const seedRes = await request.post("/api/test/seed", {
    data: { cafe: "two-shots", openOrders: 40 },
  });
  expect(seedRes.ok()).toBeTruthy();

  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 4 });

  await page.goto("/board");
  const openCards = page.locator('[data-testid="order-card"][data-status="open"]');
  await expect(openCards).toHaveCount(40);

  await page.evaluate(() => {
    window.__BQ_PERF__ = { listRenders: 0, cardRenders: 0 };
  });

  const card18 = page.getByTestId("order-card").filter({ hasText: "Order #18" });
  await card18.getByRole("button", { name: "Mark ready" }).click();
  await expect(card18).toHaveAttribute("data-status", "ready");

  // Keep counting through two more poll responses, so a board that
  // re-renders every card on each tick cannot slip between ticks.
  for (let tick = 0; tick < 2; tick += 1) {
    await page.waitForResponse(
      (res) =>
        res.url().includes("/api/orders?") &&
        res.request().method() === "GET"
    );
  }

  const perf = await page.evaluate(() => window.__BQ_PERF__);
  expect(perf?.cardRenders ?? 999).toBeLessThanOrEqual(4);

  expect(errors).toEqual([]);
});
