import { LOGIN_PAGE, LOGOUT_PAGE } from "../src/testing/fake-api";
import {
  isLate,
  isReadOnly,
  makeExperiment,
  makeInvoice,
  makeQuestion,
  makeRequest,
  onPro,
  onTrial,
  TRIAL_ENDS,
  wantsRefund,
} from "../src/testing/fixtures";
import {
  lateEmails,
  lateEntries,
  lateInvoices,
  PREVIEW,
  paidEntries,
  paidInvoices,
  readOnlyEmails,
  readOnlyEntries,
  refundEntry,
  refundedInvoices,
  trialEntries,
  trialInvoices,
  upgradeEntry,
} from "../src/testing/scenarios";
import { chatOn, expect, mainHeading, openChat, test } from "./test";

const CHECKOUT = "https://checkout.stripe.com/c/pay/test";
const PORTAL = "https://billing.stripe.com/p/session/test";

test.describe("a first visit", () => {
  test.use({ hasDemo: false });

  test("goes from the start page to a trial", async ({ api, baseURL, page }) => {
    await page.route(CHECKOUT, (route) =>
      route.fulfill({
        contentType: "text/html",
        body: `<a href="${baseURL}/account?checkout=done">Pay</a>`,
      }),
    );
    api.give("POST /v1/checkout", { url: CHECKOUT, expires_at: "", trial_days: 7 });

    await page.goto("/");
    await page.getByRole("button", { name: "Try the demo" }).click();
    await expect(mainHeading(page)).toHaveText("You're on the Free plan");
    await page.getByRole("link", { name: "Pick a plan" }).click();
    const plans = page.getByRole("heading", { name: "Pick a plan" });
    await expect(plans).toBeFocused();
    await expect(plans).toBeInViewport();
    await page.getByRole("button", { name: "Try 7 days for free" }).click();
    await page.getByRole("link", { name: "Pay" }).click();
    await expect(page.getByText("Stripe is confirming your payment…")).toBeVisible();
    await expect(page).toHaveURL(/\/account$/);

    Object.assign(api, {
      me: onTrial(),
      entries: trialEntries,
      invoices: trialInvoices,
    });
    await expect(mainHeading(page)).toHaveText("You're trying Pro until 29 December");
    await expect(page.getByRole("heading", { name: "The Pro trial started" })).toBeVisible();
    await expect(page.getByText("5 more events arrived and changed nothing")).toBeVisible();
  });
});

test("changes the plan for the price that was shown", async ({ api, page }) => {
  api.me = onPro();
  api.entries = paidEntries;
  api.give("POST /v1/subscription/preview", PREVIEW);
  api.give("POST /v1/subscription/change", {
    status: "done",
    plan: "team",
    seats: 10,
    payment_url: null,
  });

  await page.goto("/account");
  await page.getByRole("link", { name: "Change plan" }).click();
  await expect(page.getByRole("heading", { name: /^Free/ })).toBeInViewport();
  await page.getByRole("button", { name: "More seats" }).click();
  await page.getByRole("button", { name: "Change to Team" }).click();
  await page.getByRole("button", { name: "Pay $53.23 and change" }).click();
  await expect(page.getByText("Stripe is confirming Team with 10 seats…")).toBeInViewport();

  Object.assign(api, {
    me: onPro({ plan: "team", seats: 10, version: 13 }),
    entries: [upgradeEntry, ...paidEntries],
    invoices: [makeInvoice({ id: "in_4", total: 5323, amount_due: 5323, amount_paid: 5323 })],
  });
  await expect(mainHeading(page)).toHaveText("You're on Team with 10 seats");
  await expect(page.getByRole("heading", { name: "Pro changed to Team for $53.23" })).toBeVisible();
  await expect(page.getByRole("cell", { name: "$53.23" })).toBeVisible();
});

test("lets a payment fail and fixes the card after the 7 days", async ({ api, baseURL, page }) => {
  await page.route(PORTAL, (route) =>
    route.fulfill({
      contentType: "text/html",
      body: `<a href="${baseURL}/account?card=new">Save</a>`,
    }),
  );
  api.give("POST /v1/portal", { url: PORTAL });
  const fails = { next_payment_fails: true };
  api.give("POST /v1/demo/fail-payment", fails, { me: onPro(fails) });
  Object.assign(api, { me: onPro(), entries: paidEntries });
  await page.goto("/account");
  await page.getByRole("button", { name: "Make the next payment fail" }).click();
  await expect(page.getByText("Your card will be declined next time.")).toBeVisible();

  const moving = { moving_to: "2027-01-29T14:55:20Z" };
  api.give("POST /v1/demo/time", moving, {
    me: isLate({ version: 14 }),
    entries: lateEntries,
    invoices: lateInvoices,
    emails: lateEmails,
  });
  await page.getByRole("button", { name: "Skip to the next payment" }).click();
  await expect(mainHeading(page)).toHaveText("Your payment failed");
  await expect(page.getByText("Your payment didn't go through")).toBeVisible();

  api.give("POST /v1/demo/time", moving, {
    me: isReadOnly({ version: 17 }),
    entries: readOnlyEntries,
    emails: readOnlyEmails,
  });
  await page.getByRole("button", { name: "Skip 7 days" }).click();
  await expect(mainHeading(page)).toHaveText("Your account is read only");
  await expect(page.getByRole("heading", { name: "Evergreen sent a reminder" })).toBeVisible();

  await page.getByRole("button", { name: "Fix your card" }).click();
  await page.getByRole("link", { name: "Save" }).click();
  await expect(page.getByText("Stripe is charging your new card…")).toBeVisible();
  await expect(page).toHaveURL(/\/account$/);
  api.me = onPro({ version: 20 });
  await expect(mainHeading(page)).toHaveText("You're on Pro");
});

test("asks for a refund, approves it and gets the money back", async ({ api, page }) => {
  Object.assign(api, { me: onPro(), entries: paidEntries, invoices: paidInvoices });
  const { text } = wantsRefund();
  const asked = makeQuestion({ text, state: "waiting", answer: null });
  api.give("POST /v1/assistant/questions", asked, { questions: [asked] });
  await page.goto("/account");
  await openChat(page);
  await page.getByRole("button", { name: text }).click();
  await expect(page.getByText("Looking at your account")).toBeInViewport();
  Object.assign(api, { questions: [wantsRefund()], requests: [makeRequest()] });
  await page.getByRole("link", { name: "Decide on the operator page" }).click();
  await expect(mainHeading(page)).toHaveText("The operator page");

  const decided = { decided_at: TRIAL_ENDS };
  const approved = wantsRefund({ ...decided, state: "approved" });
  api.give("POST /v1/demo/refunds/in_2/decision", approved.refund, {
    me: onPro({ version: 8 }),
    questions: [approved],
    requests: [],
  });
  await page.getByRole("button", { name: "Give $10.00 back" }).click();
  await expect(page.getByText(/^You approved the refund\./)).toBeInViewport();
  await page.getByRole("link", { name: "Your account" }).click();
  await expect(page.getByText(/^Approved on .* on its way back\.$/)).toBeVisible();

  Object.assign(api, {
    me: onPro({ version: 9 }),
    entries: [refundEntry, ...paidEntries],
    invoices: refundedInvoices,
    questions: [wantsRefund({ ...decided, state: "refunded" })],
  });
  await expect(page.getByText(/^Approved on .* went back to your card\.$/)).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("cell", { name: "Refunded", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "$10.00 went back to the card" })).toBeVisible();
});

test("goes back from the chat to the page, and from there to the page before", async ({
  api,
  page,
}) => {
  api.me = onPro();
  await page.goto("/operator");
  await page.getByRole("link", { name: "Your account" }).click();
  await openChat(page);
  await expect(page).toHaveURL(/\/account#chat$/);
  await page.goBack();
  await expect(chatOn(page)).toBeHidden();
  await expect(page).toHaveURL(/\/account$/);

  await openChat(page);
  await page.reload();
  await expect(chatOn(page)).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(chatOn(page)).toBeHidden();
  await page.goBack();
  await expect(mainHeading(page)).toHaveText("The operator page");
});

test("closing the chat keeps the place on the page", async ({ api, page }) => {
  Object.assign(api, { me: onPro(), entries: paidEntries });
  await page.goto("/account");
  await expect(page.getByRole("heading", { name: "The Pro trial started" })).toBeVisible();
  await openChat(page);
  await page.evaluate(() => scrollTo(0, 400));
  await page.keyboard.press("Escape");
  await expect(chatOn(page)).toBeHidden();
  await expect(page).toHaveURL(/\/account$/);
  expect(await page.evaluate(() => scrollY)).toBe(400);
});

test("sends everything again and nothing changes", async ({ api, page }) => {
  const shuffled = (handled: number, version: number) =>
    onTrial({ version, experiment: makeExperiment("shuffle", { sent: 6, handled }) });
  Object.assign(api, { me: onTrial(), entries: trialEntries });
  api.give("POST /v1/demo/shuffle", shuffled(0, 6).experiment, { me: shuffled(2, 8) });
  await page.goto("/account");
  await page.getByRole("button", { name: "Shuffle" }).click();
  await expect(page.getByText("2 of 6 arrived.")).toBeVisible();

  const again = trialEntries.map((entry) => ({
    ...entry,
    version: entry.version + 1000,
    before: entry.after,
    changed: [],
    invoices: [],
    again: true,
  }));
  Object.assign(api, { me: shuffled(6, 12), entries: [...again, ...trialEntries] });
  await expect(page.getByText("6 events arrived again in a random order")).toBeVisible();
  await expect(mainHeading(page)).toHaveText("You're trying Pro until 29 December");
  await page.getByText("11 more events arrived and changed nothing").click();
  await expect(page.getByText("invoice.paid at 13:50, again")).toBeVisible();
});

test("an email opens from the step that wrote it", async ({ api, page }) => {
  Object.assign(api, { me: isReadOnly(), entries: readOnlyEntries, emails: readOnlyEmails });
  await page.goto("/account");
  const reminder = page.getByRole("article").filter({ hasText: "Evergreen sent a reminder" });
  await reminder.getByRole("link", { name: "Read the email" }).click();
  const email = page.getByRole("listitem").filter({ hasText: "Your payment is still open" });
  await expect(email.getByText("We still couldn't charge your card $10.00")).toBeInViewport();
});

test("keeps showing the account while the connection is gone", async ({ api, page }) => {
  api.me = onPro();
  await page.goto("/account");
  await expect(mainHeading(page)).toHaveText("You're on Pro");
  api.refuse("GET /v1/me", "server-error", 503);
  await page.waitForResponse((response) => response.status() === 503);
  await expect(mainHeading(page)).toHaveText("You're on Pro");
  api.forget();
  api.me = onPro({ plan: "team", seats: 5, version: 9 });
  await expect(mainHeading(page)).toHaveText("You're on Team with 5 seats");
});

test.describe("an operator with the link of a customer", () => {
  test.use({ hasDemo: false });

  test("logs in, lands on that customer and logs out in every tab", async ({
    api,
    baseURL,
    context,
    page,
  }) => {
    Object.assign(api, { me: isLate(), entries: lateEntries });
    await page.route(LOGIN_PAGE, (route) =>
      route.fulfill({
        contentType: "text/html",
        body: `<a href="${baseURL}/operator?code=code-1&state=state-1">Log in</a>`,
      }),
    );

    await page.goto("/operator/customers/cus-1");
    await expect(mainHeading(page)).toHaveText("There's no demo account here");
    await page.getByRole("button", { name: "Log in as an operator" }).click();
    await page.getByRole("link", { name: "Log in" }).click();
    await expect(mainHeading(page)).toHaveText("The payment failed");
    await expect(page).toHaveURL(`${baseURL}/operator/customers/cus-1`);

    await page.reload();
    const otherTab = await context.newPage();
    await otherTab.goto("/operator/customers/cus-1");
    for (const tab of [page, otherTab]) {
      await expect(mainHeading(tab)).toHaveText("The payment failed");
    }
    const logoutPage = page.waitForRequest(LOGOUT_PAGE);
    await page.getByRole("button", { name: "Log out" }).click();
    await logoutPage;
    for (const tab of [page, otherTab]) {
      await expect(mainHeading(tab)).toHaveText("There's no demo account here");
    }
    await page.reload();
    await expect(mainHeading(page)).toHaveText("There's no demo account here");
  });
});
