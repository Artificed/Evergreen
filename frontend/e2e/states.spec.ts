import type { Locator, Page } from "@playwright/test";
import { describeAccount } from "../src/account/describe-account";
import {
  forPerson,
  isLate,
  isReadOnly,
  makeExperiment,
  makeFailedEvent,
  makeMe,
  makeQuestion,
  makeRequest,
  makeWorkflow,
  onPro,
  onTrial,
  RENEWS,
  summaryOf,
  wantsRefund,
} from "../src/testing/fixtures";
import { makeHealth, TROUBLED } from "../src/testing/health";
import {
  creditInvoices,
  downgradeEntry,
  lateEmails,
  lateEntries,
  lateInvoices,
  PREVIEW,
  paidEmails,
  paidEntries,
  paidInvoices,
  readOnlyEmails,
  readOnlyEntries,
  trialEntries,
  trialInvoices,
  upgradeEntry,
} from "../src/testing/scenarios";
import {
  chatButton,
  chatOn,
  expect,
  expectAccessible,
  expectNoSidewaysScroll,
  mainHeading,
  openChat,
  test,
} from "./test";

const PAID = { me: onPro(), entries: paidEntries, invoices: paidInvoices, emails: paidEmails };

const STATES = {
  "a new account": { me: makeMe() },
  "a trial": { me: onTrial(), entries: trialEntries, invoices: trialInvoices },
  "a paid plan": PAID,
  "a plan with seats": { me: onPro({ plan: "team", seats: 10 }), entries: paidEntries },
  "a credit that pays the next month": {
    me: onPro({ credit: 4992, next_payment_amount: 0 }),
    entries: [downgradeEntry, upgradeEntry, ...paidEntries],
    invoices: creditInvoices,
  },
  "a cancelled plan": { me: onPro({ ends_at: RENEWS, next_payment_at: null }) },
  "a payment that will fail": { me: onPro({ next_payment_fails: true }), entries: paidEntries },
  "a clock that moves": { me: onPro({ moving_to: RENEWS }), entries: paidEntries },
  "a crash": {
    me: onPro({
      experiment: makeExperiment("crash", {
        crashed_at: RENEWS,
        event_type: "entitlements.active_entitlement_summary.updated",
      }),
    }),
    entries: paidEntries,
  },
  "a late payment": {
    me: isLate(),
    entries: lateEntries,
    invoices: lateInvoices,
    emails: lateEmails,
  },
  "a read only account": {
    me: isReadOnly(),
    entries: readOnlyEntries,
    invoices: lateInvoices,
    emails: readOnlyEmails,
  },
  "a plan that ended unpaid": {
    me: makeMe({ status: "canceled", version: 20 }),
    entries: readOnlyEntries,
    invoices: lateInvoices,
    emails: readOnlyEmails,
  },
  "a question on its way": {
    ...PAID,
    questions: [makeQuestion({ state: "waiting", answer: null })],
  },
  "an answer with a refund": { ...PAID, questions: [wantsRefund(), makeQuestion()] },
  "a question for a person": { ...PAID, questions: [forPerson()] },
  "an account without questions left": {
    ...PAID,
    questions: Array.from({ length: 10 }, (_, index) => makeQuestion({ id: `question-${index}` })),
  },
};

async function expectNoButtonUnderChat(page: Page) {
  const chat = await chatButton(page).evaluate((button) => button.getBoundingClientRect().left);
  const edges = await page
    .locator("main button, footer a")
    .evaluateAll((others) => others.map((other) => other.getBoundingClientRect().right));
  expect(Math.max(...edges)).toBeLessThan(chat);
}

for (const [name, state] of Object.entries(STATES)) {
  test(`${name} fits the screen and is accessible`, async ({ api, page }) => {
    Object.assign(api, state);
    await page.goto("/account");
    await expect(mainHeading(page)).toHaveText(describeAccount(state.me).title);
    await expect(page.locator("[aria-busy]")).toHaveCount(0);
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);
    if ("questions" in state) {
      await openChat(page);
      await expect(page.locator("[aria-busy]")).toHaveCount(0);
      await expectNoSidewaysScroll(page);
      await expectAccessible(page);
    }
  });
}

const FAILED = [
  makeFailedEvent(),
  makeFailedEvent({ id: "evt_2", type: "entitlements.active_entitlement_summary.updated" }),
  makeFailedEvent({ id: "evt_3", customer_id: null }),
];
const OPERATOR_PAGES = [
  { name: "a visitor's own list", address: "/operator", title: "The operator page", state: {} },
  {
    name: "a visitor's stuck events",
    address: "/operator",
    title: "3 events are stuck",
    state: { failed: FAILED },
  },
  {
    name: "a list with stuck events",
    address: "/operator",
    title: "5 events are stuck",
    state: {
      others: [summaryOf(isLate({ id: "7c21aa90" })), summaryOf(isReadOnly({ id: "b3f8e1d4" }))],
      failed: FAILED,
      queue: { waiting: 5, last_move: null },
    },
    isOperator: true,
  },
  {
    name: "a search that finds nobody",
    address: "/operator?search=cus_nobody",
    title: "Nothing is stuck",
    state: {},
    isOperator: true,
  },
  {
    name: "a visitor's own refund",
    address: "/operator",
    title: "The operator page",
    state: { me: onPro(), requests: [makeRequest(), makeRequest(forPerson())] },
  },
  {
    name: "a list with requests",
    address: "/operator",
    title: "Nothing is stuck",
    state: {
      me: onPro(),
      requests: [makeRequest(), makeRequest(forPerson(), { customer_id: "7c21aa90" })],
    },
    isOperator: true,
  },
  {
    name: "a customer with a late payment",
    address: "/operator/customers/cus-1",
    title: "The payment failed",
    state: { me: isLate(), entries: lateEntries, workflows: [makeWorkflow()] },
  },
  {
    name: "a customer who doesn't exist",
    address: "/operator/customers/nobody",
    title: "There's no customer with this ID",
    state: {},
  },
  {
    name: "a healthy site",
    address: "/health",
    title: "Everything works",
    state: { health: makeHealth() },
  },
  {
    name: "a site with warnings",
    address: "/health",
    title: "1 warning is on",
    state: { health: TROUBLED },
    isOperator: true,
  },
  {
    name: "a site that was never measured",
    address: "/health",
    title: "Nothing is measured yet",
    state: {},
  },
  {
    name: "the operator page without a login",
    address: "/operator",
    title: "There's no demo account here",
    state: {},
    hasDemo: false,
  },
  {
    name: "a login that didn't work",
    address: "/operator?error=access_denied",
    title: "The login didn't work",
    state: {},
  },
];

for (const { address, name, state, title, ...visitor } of OPERATOR_PAGES) {
  test.describe(name, () => {
    test.use(visitor);

    test("fits the smallest phone and is accessible", async ({ api, isMobile, page }) => {
      Object.assign(api, state);
      if (isMobile) {
        await page.setViewportSize({ width: 320, height: 640 });
      }
      await page.goto(address);
      await expect(mainHeading(page)).toHaveText(title);
      await expect(page.locator("[aria-busy]")).toHaveCount(0);
      await expectNoSidewaysScroll(page);
      await expectAccessible(page);
    });
  });
}

for (const width of [360, 430]) {
  test(`the chat covers no other button on a phone of ${width} pixels`, async ({ api, page }) => {
    await page.setViewportSize({ width, height: 640 });
    for (const name of ["a new account", "a paid plan", "a late payment"] as const) {
      Object.assign(api, STATES[name]);
      await page.goto("/account");
      await expect(page.locator("[aria-busy]")).toHaveCount(0);
      await expectNoButtonUnderChat(page);
    }
    Object.assign(api, STATES["a paid plan"]);
    api.give("POST /v1/subscription/preview", PREVIEW);
    await page.goto("/account/plan");
    await page.getByRole("button", { name: "Change to Team" }).click();
    await expect(page.getByRole("button", { name: "Go back" })).toBeVisible();
    await expectNoButtonUnderChat(page);
  });
}

test("long names of events fit the smallest phone", async ({ api, page }) => {
  Object.assign(api, STATES["a crash"]);
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/account");
  await page.getByText("5 more events arrived and changed nothing").click();
  await expect(page.getByText(/^entitlements\S+ at 13:50$/)).toBeVisible();
  await expectNoSidewaysScroll(page);
});

test("the price of a change fits the screen and is accessible", async ({ api, page }) => {
  api.me = onPro();
  api.give("POST /v1/subscription/preview", PREVIEW);
  await page.goto("/account/plan");
  await page.getByRole("button", { name: "Change to Team" }).click();
  await expect(page.getByRole("heading", { name: "You pay $53.23 today" })).toBeFocused();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("an answer with a price fits the smallest phone and is accessible", async ({ api, page }) => {
  const suggestion = { plan: "team", seats: 10 } as const;
  const questions = [
    makeQuestion({ id: "question-3", text: "W".repeat(500), suggestion }),
    makeQuestion({ id: "question-2", answer: "Invoice EVG-0002 was paid." }),
    forPerson({ person: { sent_at: RENEWS, answer: "Yes.\nDone.", answered_at: RENEWS } }),
  ];
  Object.assign(api, { ...PAID, questions });
  api.give("POST /v1/subscription/preview", PREVIEW);
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/account");
  await openChat(page);
  await expect(page.getByRole("heading", { name: "You pay $53.23 today" })).toBeVisible();
  await expect(page.getByRole("link", { name: "EVG-0002" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "A person answered" })).toBeVisible();
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

test("the question before a cancellation is accessible", async ({ api, page }) => {
  api.me = onPro();
  await page.goto("/account/plan");
  await page.getByRole("button", { name: "Cancel Pro" }).click();
  const dialog = page.getByRole("alertdialog", { name: "Cancel Pro?" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toHaveCSS("opacity", "1");
  await expectAccessible(page);
});

test("a problem fits the screen and is accessible", async ({ api, page }) => {
  api.refuse("GET /v1/me", "server-error", 500);
  await page.goto("/account");
  await expect(mainHeading(page)).toHaveText("Your account couldn't be loaded");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
});

const REFUSED = [
  {
    name: "a demo that can't start",
    address: "/",
    button: "Try the demo",
    neighbour: "It works without a sign-up",
    request: "POST /v1/demo/session",
    hasDemo: false,
  },
  {
    name: "a failed logout",
    address: "/operator",
    button: "Log out",
    neighbour: "Your account",
    request: "DELETE /v1/session/operator",
    isOperator: true,
  },
];

for (const { address, button, name, neighbour, request, ...visitor } of REFUSED) {
  test.describe(name, () => {
    test.use(visitor);

    test("doesn't move what's next to the button", async ({ api, page }) => {
      api.refuse(request, "server-error", 500);
      await page.goto(address);
      await expect(page.getByRole("button", { name: button })).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      const place = () => page.getByText(neighbour).boundingBox();
      const before = await place();
      await page.getByRole("button", { name: button }).click();
      await expect(page.getByRole("alert")).toBeVisible();
      expect(await place()).toEqual(before);
    });
  });
}

test("a page without updates keeps what it has and says so", async ({ api, page }) => {
  Object.assign(api, STATES["a paid plan"]);
  await page.goto("/account");
  await expect(mainHeading(page)).toHaveText("You're on Pro");
  api.refuse("GET /v1/me", "server-error", 500);
  const notice = page.getByText("The page can't get updates right now");
  await expect(notice).toBeInViewport();
  await expect(mainHeading(page)).toHaveText("You're on Pro");
  await expectNoSidewaysScroll(page);
  await expectAccessible(page);
  api.forget();
  await expect(notice).toBeHidden();
});

for (const width of [320, 1280]) {
  test(`the chat makes room for the notice at ${width} pixels`, async ({ api, page }) => {
    Object.assign(api, STATES["a paid plan"]);
    await page.setViewportSize({ width, height: 640 });
    await page.goto("/account");
    await expect(chatButton(page)).toBeVisible();
    api.refuse("GET /v1/me", "server-error", 500);
    const notice = page.getByText("The page can't get updates right now");
    await expect(notice).toBeInViewport();
    const top = await notice.evaluate((element) => element.getBoundingClientRect().top);
    const bottomOf = (part: Locator) =>
      part.evaluate((element) => element.getBoundingClientRect().bottom);
    expect(await bottomOf(chatButton(page))).toBeLessThanOrEqual(top);
    await openChat(page);
    expect(await bottomOf(chatOn(page))).toBeLessThanOrEqual(top);
    await expect(page.getByRole("textbox", { name: "Your question" })).toBeInViewport({ ratio: 1 });
  });
}

test("the chat stays at the newest question until somebody reads another one", async ({
  api,
  page,
}) => {
  const text = "What would Team cost for 10 people?";
  const earlier = Array.from({ length: 6 }, (_, index) =>
    makeQuestion({ id: `question-${6 - index}`, text: `Question ${6 - index}` }),
  );
  const asked = makeQuestion({ id: "question-7", text, state: "waiting", answer: null });
  Object.assign(api, { ...PAID, questions: earlier });
  api.give("POST /v1/assistant/questions", asked, { questions: [asked, ...earlier] });
  api.give("POST /v1/subscription/preview", PREVIEW);
  await page.goto("/account");
  await openChat(page);
  const title = (name: string) => page.getByRole("heading", { name });
  await expect(title("Question 6")).toBeInViewport();
  await expect(title("Question 1")).not.toBeInViewport();

  await page.getByRole("textbox", { name: "Your question" }).fill(text);
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(title(text)).toBeInViewport();
  const suggestion = { plan: "team", seats: 10 } as const;
  api.questions = [
    { ...asked, state: "answered", answer: "It costs $60.00.", suggestion },
    ...earlier,
  ];
  await expect(title("You pay $53.23 today")).toBeInViewport();
  await expect(title(text)).toBeInViewport();

  await title("Question 1").scrollIntoViewIfNeeded();
  await page.getByRole("button", { name: "Pay $53.23 and change" }).evaluate((button) => {
    button.closest("section")?.append("More text. ".repeat(200));
  });
  await expect(title("Question 1")).toBeInViewport();
});

test("an address that doesn't exist is accessible", async ({ page }) => {
  await page.goto("/nothing");
  await expect(mainHeading(page)).toHaveText("There's no page here");
  await expectAccessible(page);
});

test.describe("a first visit", () => {
  test.use({ hasDemo: false });

  test("the start page fits the screen, is accessible and asks for nothing", async ({
    api,
    page,
  }) => {
    await page.goto("/");
    await expect(page.getByRole("button", { name: "Try the demo" })).toBeVisible();
    const header = page.getByRole("banner");
    await expect(header.getByRole("link", { name: "Code on GitHub" })).toBeVisible();
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);
    expect(api.sent).toEqual([]);
  });

  test("a shared link has a picture", async ({ page, request }) => {
    await page.goto("/");
    const address = await page.locator('meta[property="og:image"]').getAttribute("content");
    const picture = await request.get(new URL(address ?? "").pathname);
    expect(picture.headers()["content-type"]).toBe("image/png");
  });

  test("the account page offers a new demo", async ({ page }) => {
    await page.goto("/account");
    await expect(mainHeading(page)).toHaveText("There's no demo account here");
    await expectAccessible(page);
  });
});
