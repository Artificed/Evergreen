import type { Locator, Page } from "@playwright/test";
import { makeExperiment, onPro, RENEWS } from "../src/testing/fixtures";
import { paidEntries } from "../src/testing/story";
import { expect, mainHeading, test } from "./test";

const MOST_STEPS = 30;

async function tabTo(page: Page, target: Locator) {
  for (let step = 0; step < MOST_STEPS; step += 1) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((element) => element === document.activeElement)) {
      return;
    }
  }
  throw new Error(`The keyboard doesn't reach ${target}`);
}

test("cancels a plan without a mouse", async ({ api, page }) => {
  api.me = onPro();
  api.give("POST /v1/subscription/cancel", { ends_at: RENEWS });
  await page.goto("/account");
  await expect(mainHeading(page)).toHaveText("You're on Pro");

  await tabTo(page, page.getByRole("link", { name: "Change plan" }));
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Change plan" })).toBeFocused();

  const cancel = page.getByRole("button", { name: "Cancel Pro" });
  await tabTo(page, cancel);
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("alertdialog", { name: "Cancel Pro?" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(cancel).toBeFocused();

  await page.keyboard.press("Enter");
  await expect(dialog).toBeVisible();
  const confirm = dialog.getByRole("button", { name: "Cancel Pro" });
  if (!(await confirm.evaluate((element) => element === document.activeElement))) {
    await tabTo(page, confirm);
  }
  await page.keyboard.press("Enter");
  await expect(mainHeading(page)).toBeFocused();
  await expect(page.getByText("Stripe is cancelling Pro.")).toBeVisible();
  expect(api.sent.map(({ request }) => request)).toContain("POST /v1/subscription/cancel");
});

test("skips time without a mouse and keeps the place", async ({ api, page }) => {
  api.me = onPro();
  const moving = { moving_to: RENEWS };
  api.give("POST /v1/demo/time", moving, { me: onPro(moving) });
  await page.goto("/account");
  const day = page.getByRole("button", { name: "Skip 1 day" });
  await expect(day).toBeVisible();
  await tabTo(page, day);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Moving to" })).toBeVisible();
  await expect(day).toBeFocused();
  api.me = onPro({ now: RENEWS, version: 7 });
  await expect(page.getByText("Today is Friday, 29 January")).toBeVisible();
  await expect(day).toBeFocused();
});

test("crashes the server without a mouse and keeps the place", async ({ api, page }) => {
  const crash = (changes = {}) => onPro({ experiment: makeExperiment("crash", changes) });
  Object.assign(api, { me: onPro(), entries: paidEntries });
  api.give("POST /v1/demo/crash", crash().experiment, { me: crash() });
  await page.goto("/account");
  const button = page.getByRole("button", { name: "Crash it" });
  await expect(button).toBeVisible();
  await tabTo(page, button);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Waiting for the next" })).toBeVisible();
  api.me = crash({
    crashed_at: "2026-12-23T09:00:00Z",
    event_type: "customer.updated",
    handled: 1,
    handled_at: "2026-12-23T09:00:11Z",
  });
  await expect(page.getByText("The next try finished it 11 seconds later.")).toBeVisible();
  await expect(button).toBeFocused();
});

test("reaches seats and the price without a mouse", async ({ api, page }) => {
  api.me = onPro({ plan: "team", seats: 5 });
  await page.goto("/account/plan");
  const seats = page.getByRole("spinbutton", { name: "Seats" });
  await expect(seats).toBeVisible();
  await tabTo(page, seats);
  await page.keyboard.press("ArrowUp");
  await expect(seats).toHaveValue("10");
  await expect(page.getByRole("button", { name: "Change seats" })).toBeVisible();
});

test("scrolls the chart with the arrow keys", async ({ api, page }) => {
  api.me = onPro();
  await page.goto("/account");
  const chart = page.getByRole("region", { name: /^Your days/ });
  await expect(chart).toBeVisible();
  const position = () => chart.evaluate(({ scrollLeft }) => scrollLeft);
  const before = await position();
  await tabTo(page, chart);
  await page.keyboard.press("ArrowRight");
  await expect.poll(position).toBeGreaterThan(before);
});
