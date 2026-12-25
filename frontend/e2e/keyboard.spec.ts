import type { Locator, Page } from "@playwright/test";
import { LOGOUT_PAGE } from "../src/testing/fake-api";
import {
  forPerson,
  isLate,
  makeExperiment,
  makeFailedEvent,
  makeQuestion,
  makeRequest,
  onPro,
  RENEWS,
  wantsRefund,
} from "../src/testing/fixtures";
import { lateEntries, paidEntries, paidInvoices } from "../src/testing/scenarios";
import { chatButton, chatOn, expect, mainHeading, test } from "./test";

const BUTTON_HEIGHT = 44;
const MAX_STEPS = 30;

async function tabTo(page: Page, target: Locator) {
  for (let step = 0; step < MAX_STEPS; step += 1) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((element) => element === document.activeElement)) {
      return;
    }
  }
  throw new Error(`The keyboard doesn't reach ${target}`);
}

async function openChatWithKeyboard(page: Page) {
  await expect(chatButton(page)).toBeVisible();
  await tabTo(page, chatButton(page));
  await page.keyboard.press("Enter");
  await expect(chatOn(page)).toBeVisible();
}

test("cancels a plan", async ({ api, page }) => {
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
  await expect(page.getByText("Stripe is cancelling Pro…")).toBeVisible();
  expect(api.sent.map(({ request }) => request)).toContain("POST /v1/subscription/cancel");
});

test("skips time and keeps the focus", async ({ api, page }) => {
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

test("crashes the server and keeps the focus", async ({ api, page }) => {
  const crash = (changes = {}) => onPro({ experiment: makeExperiment("crash", changes) });
  Object.assign(api, { me: onPro(), entries: paidEntries });
  api.give("POST /v1/demo/crash", crash().experiment, { me: crash() });
  await page.goto("/account");
  const button = page.getByRole("button", { name: "Crash it" });
  await expect(button).toBeVisible();
  await tabTo(page, button);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "is on its way" })).toBeVisible();
  api.me = crash({
    crashed_at: "2026-12-23T09:00:00Z",
    event_type: "customer.updated",
    handled: 1,
    handled_at: "2026-12-23T09:00:11Z",
  });
  await expect(page.getByText("The next try finished it 11 seconds later.")).toBeVisible();
  await expect(button).toBeFocused();
});

test("asks the assistant and a person", async ({ api, hasTouch, page }) => {
  Object.assign(api, { me: onPro(), invoices: paidInvoices });
  const text = "What did I pay?";
  const asked = makeQuestion({ text, state: "waiting", answer: null });
  api.give("POST /v1/assistant/questions", asked, { questions: [asked] });
  await page.goto("/account");
  await openChatWithKeyboard(page);
  const field = page.getByRole("textbox", { name: "Your question" });
  if (hasTouch) {
    await expect(page.getByRole("heading", { name: "Ask about your bill" })).toBeFocused();
    await tabTo(page, field);
  }
  await expect(field).toBeFocused();
  await page.keyboard.type(text);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Looking at your account")).toBeVisible();
  await expect(field).toHaveValue("");

  api.questions = [makeQuestion({ text, answer: "You paid $10.00 with invoice EVG-0002." })];
  await expect(page.getByRole("link", { name: "EVG-0002" })).toBeVisible();
  const person = page.getByRole("button", { name: "Ask a person" });
  await tabTo(page, person);
  const sent = forPerson({ text });
  api.give("POST /v1/assistant/questions/question-1/person", sent, { questions: [sent] });
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Sent to a person" })).toBeFocused();
});

test("asks an example and keeps the focus", async ({ api, page }) => {
  Object.assign(api, { me: onPro(), invoices: paidInvoices });
  const { text } = wantsRefund();
  const asked = makeQuestion({ text, state: "waiting", answer: null });
  api.give("POST /v1/assistant/questions", asked, { questions: [asked] });
  await page.goto("/account");
  await openChatWithKeyboard(page);
  const example = page.getByRole("button", { name: text });
  await expect(example).toBeVisible();
  await tabTo(page, example);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Looking at your account")).toBeVisible();
  await expect(example).toBeFocused();
  api.questions = [wantsRefund()];
  const decide = page.getByRole("link", { name: "Decide on the operator page" });
  await expect(decide).toBeVisible();
  await expect(example).toBeFocused();
});

test("closes the chat and gives the focus back", async ({ api, page }) => {
  api.me = onPro();
  await page.goto("/account");
  await openChatWithKeyboard(page);
  await page.keyboard.press("Escape");
  await expect(chatOn(page)).toBeHidden();
  await expect(chatButton(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await tabTo(page, page.getByRole("button", { name: "Close" }));
  await page.keyboard.press("Enter");
  await expect(chatOn(page)).toBeHidden();
  await expect(chatButton(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(chatOn(page)).toBeVisible();
  await page.goBack();
  await expect(chatOn(page)).toBeHidden();
  await expect(chatButton(page)).toBeFocused();
});

test("stays on the page when Escape closes the chat more than once", async ({ api, page }) => {
  api.me = onPro();
  await page.goto("/operator");
  await page.getByRole("link", { name: "Your account" }).click();
  await openChatWithKeyboard(page);
  const pressEscape = () => page.keyboard.press("Escape");
  await Promise.all([pressEscape(), pressEscape(), pressEscape()]);
  await expect(chatOn(page)).toBeHidden();
  await expect(chatButton(page)).toBeFocused();
  await expect(page).toHaveURL(/\/account$/);
});

test("decides about a refund", async ({ api, page }) => {
  Object.assign(api, { me: onPro(), requests: [makeRequest()] });
  api.give("POST /v1/demo/refunds/in_2/decision", wantsRefund().refund, { requests: [] });
  await page.goto("/operator");
  const approve = page.getByRole("button", { name: "Give $10.00 back" });
  await expect(approve).toBeVisible();
  await tabTo(page, approve);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Nothing is waiting right now.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Refunds and questions" })).toBeFocused();
  await expect(page.getByRole("status").filter({ hasText: "You approved" })).toBeVisible();
});

test.describe("an operator", () => {
  test.use({ isOperator: true });

  test("finds a customer", async ({ api, page }) => {
    Object.assign(api, { me: isLate(), entries: lateEntries });
    await page.goto("/operator");
    const field = page.getByRole("textbox", { name: "Whole ID of a customer or a test clock" });
    await expect(field).toBeVisible();
    await tabTo(page, field);
    await page.keyboard.type("cus-1");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/search=cus-1$/);
    await tabTo(page, page.getByRole("link", { name: "cus-1" }));
    await page.keyboard.press("Enter");
    await expect(mainHeading(page)).toHaveText("The payment failed");
    await expect(mainHeading(page)).toBeFocused();
    await page.goBack();
    await expect(field).toHaveValue("cus-1");
  });

  test("sends events back and keeps the focus", async ({ api, page }) => {
    Object.assign(api, { failed: [makeFailedEvent()], queue: { waiting: 1, last_move: null } });
    const started_at = new Date().toISOString();
    const moved = { waiting: 0, last_move: { status: "completed", started_at, moved: 1 } } as const;
    api.give("POST /v1/admin/dead-letters/redrive", { events: 1 }, { queue: moved });
    await page.goto("/operator");
    const back = page.getByRole("button", { name: "Send everything back" });
    await expect(back).toBeVisible();
    await tabTo(page, back);
    await page.keyboard.press("Enter");
    await expect(
      page.getByRole("status").filter({ hasText: "Everything went back" }),
    ).toBeVisible();
    await expect(back).toBeFocused();
    api.failed = [];
    await expect(mainHeading(page)).toHaveText("Nothing is stuck");
  });

  test("logs out", async ({ page }) => {
    await page.goto("/operator/customers/cus-1");
    const logOut = page.getByRole("button", { name: "Log out" });
    await expect(logOut).toBeVisible();
    await tabTo(page, logOut);
    const logoutPage = page.waitForRequest(LOGOUT_PAGE);
    await page.keyboard.press("Enter");
    await logoutPage;
    await page.waitForURL("/operator");
    await expect(mainHeading(page)).toHaveText("The operator page");
    await expect(page.getByText("You only see your own demo account.")).toBeVisible();
  });
});

test("changes the number of seats", async ({ api, page }) => {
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

test("the notice about missing updates never covers what has the focus", async ({ api, page }) => {
  Object.assign(api, { me: onPro(), entries: paidEntries });
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/account");
  await expect(mainHeading(page)).toHaveText("You're on Pro");
  api.refuse("GET /v1/me", "server-error", 500);
  const notice = page.getByText("The page can't get updates right now");
  await expect(notice).toBeInViewport();
  const edge = await notice.evaluate((element) => element.getBoundingClientRect().top);

  const roomOfFocused = () =>
    page.locator(":focus").evaluate(
      (element, { edge, max }) => {
        const { height, top } = element.getBoundingClientRect();
        return edge - top - Math.min(height, max);
      },
      { edge, max: BUTTON_HEIGHT },
    );
  const last = page.getByRole("link", { name: "Health of the site" });
  while (!(await last.evaluate((element) => element === document.activeElement))) {
    await page.keyboard.press("Tab");
    await expect.poll(roomOfFocused).toBeGreaterThanOrEqual(0);
  }
});
