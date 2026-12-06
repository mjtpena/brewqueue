import { test, expect } from "@playwright/test";

test("sold out toggle updates an open mobile menu without reload", async ({
  page,
  context,
  request,
}) => {
  const errors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("pageerror", (err) => errors.push(err.message));

  const seedRes = await request.post("/api/test/seed", {
    data: { cafe: "two-shots", openOrders: 10 },
  });
  expect(seedRes.ok()).toBeTruthy();

  // The customer already has the menu open; it must update via delta sync.
  await page.goto("/menu/two-shots");
  const bananaRow = page.getByTestId("mobile-item-banana-bread");
  await expect(bananaRow).not.toContainText("Sold out");

  const portal = await context.newPage();
  portal.on("pageerror", (err) => errors.push(err.message));
  await portal.goto("/portal");
  const toggleBtn = portal.getByRole("button", {
    name: "Toggle Banana Bread availability",
  });
  await toggleBtn.click();
  await expect(toggleBtn).toHaveText("Restock item");

  await expect(bananaRow).toContainText("Sold out");
  await expect(bananaRow.getByRole("button", { name: "Unavailable" })).toBeDisabled();

  expect(errors).toEqual([]);
});
