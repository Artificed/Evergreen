import { describeAccount } from "../src/account/describe-account";
import {
  isLate,
  isReadOnly,
  makeExperiment,
  makeMe,
  onPro,
  onTrial,
  RENEWS,
} from "../src/testing/fixtures";
import {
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
} from "../src/testing/story";
import { expect, expectAccessible, expectNoSidewaysScroll, mainHeading, test } from "./test";

const STATES = {
  "a new account": { me: makeMe() },
  "a trial": { me: onTrial(), entries: trialEntries, invoices: trialInvoices },
  "a paid plan": {
    me: onPro(),
    entries: paidEntries,
    invoices: paidInvoices,
    emails: paidEmails,
  },
  "a plan with seats": { me: onPro({ plan: "team", seats: 10 }), entries: paidEntries },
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
};

for (const [name, state] of Object.entries(STATES)) {
  test(`${name} fits the screen and is accessible`, async ({ api, page }) => {
    Object.assign(api, state);
    await page.goto("/account");
    await expect(mainHeading(page)).toHaveText(describeAccount(state.me).title);
    await expect(page.locator("[aria-busy]")).toHaveCount(0);
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);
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
    await expectNoSidewaysScroll(page);
    await expectAccessible(page);
    expect(api.sent).toEqual([]);
  });

  test("the account page offers a new demo", async ({ page }) => {
    await page.goto("/account");
    await expect(mainHeading(page)).toHaveText("There's no demo account here");
    await expectAccessible(page);
  });
});
