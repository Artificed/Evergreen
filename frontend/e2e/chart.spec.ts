import { isLate, onPro, onTrial } from "../src/testing/fixtures";
import { lateEntries, paidEntries, trialEntries } from "../src/testing/scenarios";
import { expect, mainHeading, test } from "./test";

test.beforeEach(({ api }) => {
  api.me = isLate();
  api.entries = lateEntries;
});

test("a mark leads to its day", async ({ page }) => {
  await page.goto("/account");
  await page.getByRole("link", { name: "29 January: Not paid" }).click();
  await expect(page).toHaveURL(/#day-\d+$/);
  await expect(page.getByRole("heading", { name: "Friday, 29 January" })).toBeInViewport();
});

test("a mark opens with Enter, but not when a mouse pulls the chart", async ({
  isMobile,
  page,
}) => {
  test.skip(isMobile, "A finger scrolls the chart by itself");
  await page.goto("/account");
  const chart = page.getByRole("region", { name: /^Your days/ });
  const position = () => chart.evaluate(({ scrollLeft }) => scrollLeft);
  const mark = page.getByRole("link", { name: "29 January: Not paid" });
  const box = await mark.boundingBox();
  if (!box) {
    throw new Error("The mark isn't on the screen");
  }
  const [x, y] = [box.x + 10, box.y + box.height / 2];
  const before = await position();
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 200, y, { steps: 8 });
  await page.mouse.up();
  expect(await position()).toBe(before - 200);
  await expect(page).toHaveURL(/\/account$/);
  await mark.press("Enter");
  await expect(page).toHaveURL(/#day-\d+$/);
});

for (const [name, address] of [
  ["the start page", "/"],
  ["the account", "/account"],
] as const) {
  test(`a mouse on the chart doesn't move ${name}`, async ({ page }) => {
    await page.setViewportSize({ width: 393, height: 800 });
    await page.goto(address);
    const below = page.getByRole("heading", { name: /^What (to do in the demo|happened)$/ });
    const top = () => below.evaluate((it) => it.getBoundingClientRect().top + window.scrollY);
    const before = await top();
    const chart = page.locator("figure section");
    const day = page.getByText(/^[A-Z][a-z]+day, \d{1,2} [A-Z][a-z]+: /);
    for (const x of [40, 90, 140, 190, 240]) {
      await chart.hover({ position: { x, y: 60 } });
      await expect(day).toBeVisible();
      expect(await top()).toBe(before);
    }
  });
}

test("a phone names the failed payment next to the skip buttons too", async ({
  isMobile,
  page,
}) => {
  await page.goto("/account");
  await expect(mainHeading(page)).toHaveText("Your payment failed");
  await expect(page.getByText(/^Your payment failed\. You can fix/)).toBeVisible({
    visible: isMobile,
  });
});

test("skipping time moves the chart to the new day", async ({ api, page }) => {
  Object.assign(api, { me: onTrial(), entries: trialEntries });
  await page.goto("/account");
  const today = page.locator("svg .date");
  await expect(today).toHaveText("22 Dec");
  const left = await today.boundingBox();

  const landing = "2026-12-29T14:55:20Z";
  const moving = { moving_to: landing };
  api.give("POST /v1/demo/time", moving, { me: onTrial(moving) });
  await page.getByRole("button", { name: "Skip to the next payment" }).click();
  await expect(page.getByText("Moving to Tuesday, 29 December")).toBeVisible();
  await expect(today).toHaveText("25 Dec");

  Object.assign(api, { me: onPro({ now: landing, version: 9 }), entries: paidEntries });
  await expect(mainHeading(page)).toHaveText("You're on Pro");
  await expect(today).toHaveText("29 Dec");
  await page.getByRole("region", { name: /^Your days/ }).scrollIntoViewIfNeeded();
  await expect(page.getByRole("link", { name: "29 December: Paid $10.00" })).toBeInViewport();
  await expect.poll(async () => (await today.boundingBox())?.x).toBeCloseTo(left?.x ?? 0, 0);
});
