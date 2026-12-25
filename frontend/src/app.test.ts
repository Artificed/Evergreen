import { readFileSync } from "node:fs";
import { fireEvent, screen, waitFor, within } from "@testing-library/dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Experiment, ExperimentKind, TimelineEntry } from "@/api/queries";
import { demoVisit } from "@/api/visit";
import { goTo, reload } from "@/lib/leave";
import type { PlanName } from "@/plans/plans";
import { button, heading, link } from "@/testing/find";
import {
  isLate,
  isReadOnly,
  makeEntry,
  makeExperiment,
  makeInvoice,
  makeMe,
  onPro,
  onTrial,
  RENEWS,
  TODAY,
  TOMORROW,
} from "@/testing/fixtures";
import { openPage } from "@/testing/open-page";
import { device } from "@/testing/setup";
import {
  lateEntries,
  lateInvoices,
  PREVIEW,
  paidEntries,
  readOnlyEmails,
  readOnlyEntries,
  trialEntries,
} from "@/testing/story";

vi.mock(import("@/lib/leave"), async (load) => ({
  ...(await load()),
  goTo: vi.fn(),
  reload: vi.fn(),
}));

beforeEach(() => {
  vi.mocked(goTo).mockClear();
});

describe("the start page", () => {
  it("starts a demo and shows the account", async () => {
    const { user, api } = openPage("/", { signedIn: false });
    await user.click(await button("Try the demo"));
    expect(await heading("You're on the Free plan")).toBeVisible();
    expect(api.sent.map(({ request }) => request)).toContain("POST /v1/demo/session");
  });

  it("says that the mouse can point at a day", async () => {
    openPage("/", { signedIn: false });
    expect(await screen.findByText(/Point at a day to see its plan\.$/)).toBeVisible();
  });

  it("doesn't mention pointing at a day on a touchscreen", async () => {
    device.isTouch = true;
    openPage("/", { signedIn: false });
    expect(await screen.findByText("An example of a subscription, day by day")).toBeVisible();
  });

  it("leaves visitors where they went before the account was ready", async () => {
    const { user, api } = openPage("/", { signedIn: false });
    const answer = api.hold("POST /v1/demo/session");
    await user.click(await button("Try the demo"));
    await user.click(await link("Operator page"));
    expect(await heading("There's no demo account here")).toBeVisible();
    answer();
    expect(await heading("The operator page")).toBeVisible();
  });

  it("offers the way back to a demo that is still there", async () => {
    const { user } = openPage("/");
    await user.click(await screen.findByRole("link", { name: "Back to your demo" }));
    expect(await heading("You're on the Free plan")).toBeVisible();
  });

  it("offers the way back to a demo that another tab started", async () => {
    const { api, user } = openPage("/account", { signedIn: false });
    expect(await heading("There's no demo account here")).toBeVisible();
    await user.click(await link("Evergreen"));
    expect(await button("Try the demo")).toBeVisible();
    api.signedIn = true;
    demoVisit.remember(TOMORROW);
    fireEvent(window, new StorageEvent("storage"));
    expect(await link("Back to your demo")).toBeVisible();
  });

  it("says when all demo accounts are taken", async () => {
    const { user, api } = openPage("/", { signedIn: false });
    api.refuse("POST /v1/demo/session", "demo-limit", 429);
    await user.click(await button("Try the demo"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "All demo accounts for today are taken",
    );
  });
});

describe("a bug", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows a message instead of the page, and the other pages still work", async () => {
    const report = vi.spyOn(window, "reportError").mockImplementation(() => {});
    const { user } = openPage("/account", { me: { ...onPro(), plan: "gold" as PlanName } });
    expect(await heading("This page stopped working")).toHaveFocus();
    expect(report).toHaveBeenCalledWith(new Error("There is no plan called gold"));
    await user.click(await button("Load the page again"));
    expect(reload).toHaveBeenCalled();
    await user.click(await link("Evergreen"));
    expect(await heading("A subscription you can fast forward")).toBeVisible();
  });
});

describe("the account", () => {
  it("needs a demo account and can start one", async () => {
    const { user } = openPage("/account", { signedIn: false });
    expect(await heading("There's no demo account here")).toBeVisible();
    await user.click(await button("Start a new demo"));
    expect(await heading("You're on the Free plan")).toHaveFocus();
  });

  it("can be loaded again after a problem", async () => {
    const { user, api } = openPage("/account");
    api.refuse("GET /v1/me", "server-error", 500);
    expect(await heading("Your account couldn't be loaded")).toBeVisible();
    api.forget();
    await user.click(await button("Try again"));
    expect(await heading("You're on the Free plan")).toBeVisible();
  });

  it("can be loaded again when the login couldn't be checked", async () => {
    const { user, api } = openPage("/account");
    api.refuse("POST /v1/session/refresh", "server-error", 500);
    expect(await heading("Your account couldn't be loaded")).toBeVisible();
    api.forget();
    await user.click(await button("Try again"));
    expect(await heading("You're on the Free plan")).toBeVisible();
  });

  it("notices that the demo is over", async () => {
    const { api, look } = openPage("/account");
    await heading("You're on the Free plan");
    api.refuse("GET /v1/me", "account-gone", 410);
    await look({});
    expect(await heading("There's no demo account here")).toBeVisible();
  });

  it("shows what happened, the invoices and what can be used", async () => {
    const { user } = openPage("/account", {
      me: isLate(),
      entries: lateEntries,
      invoices: [...lateInvoices, makeInvoice({ id: "in_0", page_url: null, status: "void" })],
    });
    expect(await heading("Your payment failed")).toBeVisible();
    const failed = await screen.findByRole("heading", { name: "The payment of $10.00 failed" });
    const day = within(failed.closest("li") as HTMLElement);
    expect(day.getByText("Warning on")).toBeVisible();
    await user.click(day.getByText("2 more events arrived and changed nothing"));
    expect(day.getByText("customer.subscription.updated at 14:55")).toBeVisible();
    expect(await screen.findByRole("cell", { name: "Not paid" })).toHaveClass("text-alarm");
    expect(screen.queryByText(/Your card won't be charged/)).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Invoice of 29 January on Stripe's page" }),
    ).toHaveAttribute("href", "https://invoice.stripe.com/i/test");
    expect(screen.getByText("Needs Team")).toBeVisible();
    expect(screen.queryByRole("link", { name: "Change plan" })).not.toBeInTheDocument();
  });

  it("leads to the plans until there is one", async () => {
    const { look } = openPage("/account");
    expect(await link("Pick a plan")).toHaveAttribute("href", "#plans");
    expect(screen.getByRole("heading", { name: "Pick a plan" })).toHaveAttribute("id", "plans");
    await look({ me: onPro() });
    expect(await link("Change plan")).toBeVisible();
    expect(screen.queryByRole("link", { name: "Pick a plan" })).not.toBeInTheDocument();
  });

  it("says which payments went back to the card", async () => {
    openPage("/account", {
      me: onPro(),
      invoices: [
        makeInvoice({ id: "in_2", refunded: 1000 }),
        makeInvoice({ id: "in_1", refunded: 400 }),
      ],
    });
    expect(await screen.findByRole("cell", { name: "Refunded" })).toBeVisible();
    expect(screen.getByRole("cell", { name: "Partly refunded" })).toBeVisible();
  });

  it("says how to get a payment back for 14 days", async () => {
    const paid = makeInvoice({ paid_at: TODAY });
    const { look } = openPage("/account", { me: onPro(), invoices: [paid] });
    const hint = "The assistant can ask for a refund up to 14 days after a payment.";
    expect(await screen.findByText(hint)).toBeVisible();
    await look({ me: onPro({ now: "2027-01-05T13:50:20Z", version: 7 }) });
    await waitFor(() => expect(screen.queryByText(hint)).not.toBeInTheDocument());
    await look({ me: onPro({ version: 8 }), invoices: [{ ...paid, refunded: 1000 }] });
    expect(await screen.findByRole("cell", { name: "Refunded" })).toBeVisible();
    expect(screen.queryByText(hint)).not.toBeInTheDocument();
  });

  it("says that nobody charges the unpaid invoice of a plan that has ended", async () => {
    openPage("/account", {
      me: makeMe({ status: "canceled", version: 20 }),
      invoices: lateInvoices,
    });
    expect(
      await screen.findByText("Your card won't be charged for unpaid invoices anymore."),
    ).toBeVisible();
    expect(screen.getByRole("cell", { name: "Not paid" })).not.toHaveClass("text-alarm");
  });

  it("says that a late account is read only", async () => {
    openPage("/account", { me: isReadOnly(), entries: readOnlyEntries });
    expect(await heading("Your account is read only")).toBeVisible();
    expect(screen.getByText("50, read only")).toBeVisible();
    expect(await screen.findByText("Read only on")).toBeVisible();
  });

  it("opens an email from the step that wrote it", async () => {
    const { user } = openPage("/account", {
      me: isReadOnly(),
      entries: readOnlyEntries,
      emails: readOnlyEmails,
    });
    const reminder = await screen.findByRole("heading", { name: "Evergreen sent a reminder" });
    const step = within(reminder.closest("article") as HTMLElement);
    expect(step.getByText(/^The account becomes read only 7 days after/)).toBeVisible();
    const subject = await screen.findByText("Your payment is still open");
    const email = within(subject.closest("li") as HTMLElement).getByText(
      /^We still couldn't charge/,
    );
    expect(email).not.toBeVisible();
    await user.click(step.getByRole("link", { name: "Read the email" }));
    expect(email).toBeVisible();
  });

  it.each([
    ["events", "GET /v1/timeline", /^Nothing yet\./],
    ["invoices", "GET /v1/invoices", "There are no invoices yet."],
    ["emails", "GET /v1/inbox", /^No emails yet\./],
  ])("says when the %s can't be loaded, and loads them again", async (_, request, empty) => {
    const { user, api } = openPage("/account");
    api.refuse(request, "server-error", 500);
    expect(await screen.findByRole("alert")).toHaveTextContent("Reference: req-1");
    api.forget();
    await user.click(await button("Try again"));
    expect(await screen.findByText(empty)).toBeVisible();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  describe("without a connection", () => {
    beforeEach(() => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    it("says that it can be out of date until the next answer", async () => {
      const { api, look } = openPage("/account", { me: onPro() });
      await heading("You're on Pro");
      api.refuse("GET /v1/me", "server-error", 500);
      await look({});
      expect(await screen.findByText(/^The page can't get updates right now/)).toBeVisible();
      expect(await heading("You're on Pro")).toBeVisible();
      api.forget();
      await look({});
      expect(screen.queryByText(/^The page can't get updates right now/)).not.toBeInTheDocument();
    });

    it("keeps the old list and loads the new one as soon as it can", async () => {
      const { api, look } = openPage("/account", { me: onTrial(), entries: trialEntries });
      const old = "The Pro trial started";
      expect(await screen.findByRole("heading", { name: old })).toBeVisible();
      api.refuse("GET /v1/timeline", "server-error", 500);
      const asked = () => api.sent.filter(({ request }) => request === "GET /v1/timeline").length;
      const before = asked();
      await look({ me: onPro({ version: 9 }), entries: paidEntries });
      await waitFor(() => expect(asked()).toBe(before + 1));
      expect(screen.getByRole("heading", { name: old })).toBeVisible();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
      api.forget();
      vi.advanceTimersByTime(10_000);
      const paid = "The trial ended and $10.00 was paid";
      expect(await screen.findByRole("heading", { name: paid })).toBeVisible();
    });

    it("tries again by itself when nothing could be loaded", async () => {
      const { api } = openPage("/account", { invoices: lateInvoices });
      api.refuse("GET /v1/invoices", "server-error", 500);
      expect(await screen.findByRole("alert")).toBeVisible();
      const answer = api.hold("GET /v1/invoices");
      vi.advanceTimersByTime(10_000);
      expect(await button("Trying again…")).toHaveAttribute("aria-disabled", "true");
      expect(screen.getByRole("alert")).toBeVisible();
      api.forget();
      answer();
      expect(await screen.findByRole("cell", { name: "Not paid" })).toBeVisible();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });

  it("opens Stripe's page to fix the card", async () => {
    const { user, api } = openPage("/account", { me: isLate() });
    api.give("POST /v1/portal", { url: "https://billing.stripe.com/p/session/test" });
    await user.click(await button("Fix your card"));
    await waitFor(() =>
      expect(goTo).toHaveBeenCalledWith("https://billing.stripe.com/p/session/test"),
    );
  });

  it.each([
    ["Fix your card", isLate()],
    ["Try 7 days for free", makeMe()],
  ])("can go to Stripe again after coming back with %s", async (name, me) => {
    const { user, api } = openPage("/account", { me });
    api.give("POST /v1/portal", { url: "https://billing.stripe.com/p/session/test" });
    api.give("POST /v1/checkout", { url: "https://checkout.stripe.com/test" });
    await user.click(await button(name));
    await waitFor(() => expect(goTo).toHaveBeenCalledOnce());
    expect(await button("Opening Stripe…")).toHaveAttribute("aria-disabled", "true");
    fireEvent(window, new PageTransitionEvent("pageshow", { persisted: true }));
    await user.click(await button(name));
    await waitFor(() => expect(goTo).toHaveBeenCalledTimes(2));
  });

  it("goes to Stripe without waiting for the account", async () => {
    const { user, api } = openPage("/account", { me: isLate() });
    api.give("POST /v1/portal", { url: "https://billing.stripe.com/p/session/test" });
    await button("Fix your card");
    api.hold("GET /v1/me");
    await user.click(await button("Fix your card"));
    await waitFor(() => expect(goTo).toHaveBeenCalledOnce());
  });

  it("doesn't go to Stripe when the visitor is on another page by then", async () => {
    const { user, api } = openPage("/account", { me: isLate() });
    api.give("POST /v1/portal", { url: "https://billing.stripe.com/p/session/test" });
    const answer = api.hold("POST /v1/portal");
    await user.click(await button("Fix your card"));
    await user.click(screen.getByRole("link", { name: "Operator page" }));
    await heading("The operator page");
    answer();
    await user.click(screen.getByRole("link", { name: "Your account" }));
    expect(await button("Fix your card")).toBeVisible();
    expect(api.sent.map(({ request }) => request)).toContain("POST /v1/portal");
    expect(goTo).not.toHaveBeenCalled();
  });

  it("undoes a cancellation", async () => {
    const { user, api, look } = openPage("/account", {
      me: onPro({ ends_at: RENEWS, next_payment_at: null }),
    });
    api.give("POST /v1/subscription/resume", { ends_at: null });
    await user.click(await button("Keep Pro"));
    expect(await screen.findByText("Stripe is undoing the cancellation…")).toBeVisible();
    await look({ me: onPro({ version: 7 }) });
    expect(await heading("You're on Pro")).toBeVisible();
    expect(screen.queryByText("Stripe is undoing the cancellation…")).not.toBeInTheDocument();
  });
});

describe("the time machine", () => {
  const requests = (api: ReturnType<typeof openPage>["api"]) =>
    api.sent.filter(({ request }) => request.startsWith("POST /v1/demo/"));

  it("isn't there before the first plan", async () => {
    openPage("/account");
    await heading("You're on the Free plan");
    expect(screen.queryByRole("region", { name: "Time machine" })).not.toBeInTheDocument();
  });

  it.each([
    ["Skip 1 day", "day"],
    ["Skip 7 days", "week"],
    ["Skip to the next payment", "renewal"],
  ])("can %s and waits for the clock", async (name, skip) => {
    const { user, api, look } = openPage("/account", { me: onTrial() });
    api.give("POST /v1/demo/time", { moving_to: RENEWS });
    const jump = await button(name);
    const answer = api.hold("POST /v1/demo/time");
    api.me = onTrial({ moving_to: RENEWS });
    await user.click(jump);
    expect(await screen.findByText("Skipping ahead…")).toBeVisible();
    answer();
    expect(await screen.findByText("Moving to Friday, 29 January")).toBeVisible();
    expect(requests(api)).toEqual([{ request: "POST /v1/demo/time", body: { skip } }]);
    await user.click(jump);
    await user.click(await button("Make the next payment fail"));
    expect(requests(api)).toHaveLength(1);

    await look({ me: onPro({ now: RENEWS, version: 9 }) });
    expect(await screen.findByText("Today is Friday, 29 January")).toBeVisible();
    expect(jump).not.toHaveAttribute("aria-disabled", "true");
  });

  it("skips to the end of a cancelled plan, which has no payment that could fail", async () => {
    openPage("/account", { me: onPro({ ends_at: RENEWS }) });
    expect(await button("Skip to the end of Pro")).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Make the next/ })).not.toBeInTheDocument();
  });

  it("only skips days while a payment is late", async () => {
    openPage("/account", { me: isLate({ next_payment_fails: true }) });
    expect(await button("Skip 7 days")).toBeVisible();
    expect(await button("Fix your card")).toBeVisible();
    expect(screen.getByText(/^Your payment failed\. You can fix your card/)).toBeVisible();
    for (const name of [/^Skip to/, /^Make the next/, "Use a working card"]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
    }
    expect(screen.queryByText(/^Your card will be declined next time/)).not.toBeInTheDocument();
  });

  it("makes the next payment fail and offers a card that works", async () => {
    const { user, api } = openPage("/account", { me: onPro() });
    api.give("POST /v1/demo/fail-payment", { next_payment_fails: true });
    api.give("POST /v1/portal", { url: "https://billing.stripe.com/p/session/test" });
    const fail = await button("Make the next payment fail");
    api.me = onPro({ next_payment_fails: true });
    await user.click(fail);
    expect(
      await screen.findByText(
        "Your card will be declined next time. Skip to the next payment to see what happens.",
      ),
    ).toBeVisible();
    expect(screen.getByText("4242 4242 4242 4242")).toBeVisible();
    await user.click(await button("Use a working card"));
    await waitFor(() =>
      expect(goTo).toHaveBeenCalledWith("https://billing.stripe.com/p/session/test"),
    );
  });

  it("uses up a credit that would pay the next payment", async () => {
    const { user, api, look } = openPage("/account", {
      me: onPro({ credit: 4992, next_payment_amount: 0 }),
    });
    api.give("POST /v1/demo/fail-payment", { next_payment_fails: false });
    const hint = "Making the next payment fail also uses up your credit of $49.92.";
    expect(await screen.findByText(hint)).toBeVisible();
    await user.click(await button("Make the next payment fail"));
    await waitFor(() => expect(requests(api)).toHaveLength(1));
    expect(await button("Changing the card…")).toHaveAttribute("aria-disabled", "true");
    await look({ me: onPro({ next_payment_fails: true, version: 7 }) });
    expect(await screen.findByText(/^Your card will be declined next time/)).toBeVisible();
    expect(screen.queryByText(hint)).not.toBeInTheDocument();
  });

  it("only talks about a credit that pays the whole next payment", async () => {
    openPage("/account", { me: onPro({ credit: 500, next_payment_amount: 500 }) });
    expect(await button("Make the next payment fail")).toBeVisible();
    expect(screen.queryByText(/uses up your credit/)).not.toBeInTheDocument();
  });

  it("says when the clock can't be moved", async () => {
    const { user, api } = openPage("/account", { me: onPro() });
    api.refuse("POST /v1/demo/time", "change-in-progress", 409);
    await user.click(await button("Skip 1 day"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Another change is still running");
  });
});

describe("trying to break it", () => {
  const trial = (kind: ExperimentKind, changes: Partial<Experiment>) =>
    onTrial({ experiment: makeExperiment(kind, changes) });

  it("is possible after the first event", async () => {
    const { look } = openPage("/account");
    expect(await screen.findByText(/^Nothing yet\./)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Send again" })).not.toBeInTheDocument();
    await look({ me: onTrial(), entries: trialEntries });
    expect(await button("Send again")).toHaveAccessibleDescription(
      "The last event arrives 10 more times.",
    );
  });

  it("leads to the code that handles the events", async () => {
    openPage("/account", { me: onTrial(), entries: trialEntries });
    const { href } = await screen.findByRole<HTMLAnchorElement>("link", { name: "See the code" });
    const [, file] = href.split("/blob/main/");
    expect(readFileSync(`../${file}`, "utf8")).toContain("def process(");
  });

  it("shows how far it is, and does one thing at a time", async () => {
    const { user, api, look } = openPage("/account", { me: onTrial(), entries: trialEntries });
    const running = trial("resend", { handled: 4 });
    api.give("POST /v1/demo/resend", running.experiment, { me: running });
    await user.click(await button("Send again"));
    expect(await screen.findByText(/4 of 10 arrived\.$/)).toBeVisible();
    for (const name of ["Send again", "Shuffle", "Crash it"]) {
      expect(await button(name)).toHaveAttribute("aria-disabled", "true");
    }
    await look({ me: trial("resend", { handled: 10 }) });
    expect(await screen.findByText(/^The last event arrived 10 more times/)).toBeVisible();
    expect(await button("Shuffle")).not.toHaveAttribute("aria-disabled", "true");
  });

  it("waits for the clock", async () => {
    openPage("/account", { me: onPro({ moving_to: RENEWS }), entries: trialEntries });
    expect(await button("Crash it")).toHaveAttribute("aria-disabled", "true");
  });

  it("says when there are no tries left", async () => {
    const { user, api } = openPage("/account", { me: onTrial(), entries: trialEntries });
    api.refuse("POST /v1/demo/crash", "experiment-limit", 429);
    await user.click(await button("Crash it"));
    expect(await screen.findByRole("alert")).toHaveTextContent("has used all of its 20 tries");
  });

  it("tells which events came again, and which one needed another try", async () => {
    const [newest] = trialEntries;
    const { after } = newest as TimelineEntry;
    const again = makeEntry("invoice.payment_failed", after, after, { again: true });
    const crashed = makeEntry("customer.updated", after, after, { tries: 2 });
    const { user } = openPage("/account", {
      me: onTrial(),
      entries: [{ ...again, id: "evt_same" }, { ...crashed, id: "evt_same" }, ...trialEntries],
    });
    await user.click(await screen.findByText("7 more events arrived and changed nothing"));
    expect(screen.getByText("invoice.payment_failed at 13:50, again")).toBeVisible();
    expect(screen.getByText("customer.updated at 13:50, after 2 tries")).toBeVisible();
    expect(screen.queryByText("The card was declined")).not.toBeInTheDocument();
  });
});

describe("coming back from Stripe's card page", () => {
  it("waits until the late payment is paid", async () => {
    const { look } = openPage("/account?card=new", { me: isLate() });
    expect(await screen.findByText("Stripe is charging your new card…")).toBeVisible();
    await look({ me: isLate({ version: 14 }) });
    expect(screen.getByText("Stripe is charging your new card…")).toBeVisible();
    await look({ me: onPro({ version: 15 }) });
    expect(await heading("You're on Pro")).toBeVisible();
    expect(screen.queryByText(/^Stripe is charging/)).not.toBeInTheDocument();
  });

  it("says that the card was saved when nothing is late", async () => {
    openPage("/account?card=new", { me: onPro() });
    expect(await screen.findByText("Stripe saved your new card.")).toBeVisible();
  });

  describe("when nothing happens", () => {
    beforeEach(() => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    it("suggests another card", async () => {
      openPage("/account?card=new", { me: isLate() });
      await screen.findByText("Stripe is charging your new card…");
      vi.advanceTimersByTime(31_000);
      expect(await screen.findByText(/try another one\.$/)).toBeVisible();
    });

    it("goes back to the usual text after a while", async () => {
      openPage("/account?card=new", { me: onPro() });
      await screen.findByText("Stripe saved your new card.");
      vi.advanceTimersByTime(31_000);
      expect(await screen.findByText(/^It costs \$10\.00 a month\./)).toBeVisible();
    });
  });
});

describe("moving between the pages", () => {
  it("puts the keyboard at the new page's heading and changes the title", async () => {
    const { user } = openPage("/account", { me: onPro() });
    expect(await heading("You're on Pro")).not.toHaveFocus();
    expect(document.title).toBe("Your account - Evergreen");
    await user.click(await screen.findByRole("link", { name: "Change plan" }));
    expect(await screen.findByRole("heading", { name: "Change plan" })).toHaveFocus();
    expect(document.title).toBe("Change plan - Evergreen");
    await user.click(await screen.findByRole("link", { name: "Back to your account" }));
    expect(await heading("You're on Pro")).toHaveFocus();
    expect(document.title).toBe("Your account - Evergreen");
  });

  it("only links the marks of the chart where the days are listed", async () => {
    const { user } = openPage("/", { me: onTrial(), entries: trialEntries });
    const name = /: Trial started$/;
    expect(await screen.findByText(name)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name })).not.toBeInTheDocument();
    await user.click(await screen.findByRole("link", { name: "Back to your demo" }));
    expect(await screen.findByRole("link", { name })).toBeVisible();
  });
});

describe("a new plan", () => {
  it("goes to Stripe's page for a trial of Pro", async () => {
    const { user, api } = openPage("/account");
    api.give("POST /v1/checkout", {
      url: "https://checkout.stripe.com/test",
      expires_at: "",
      trial_days: 7,
    });
    await user.click(await button("Try 7 days for free"));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith("https://checkout.stripe.com/test"));
    expect(api.sent).toContainEqual({
      request: "POST /v1/checkout",
      body: { plan: "pro", seats: 1 },
    });
  });

  it("has seats for Team, five at a time", async () => {
    const { user, api } = openPage("/account");
    api.refuse("POST /v1/checkout", "already-subscribed", 409);
    expect(await screen.findByText(/Every 5 seats cost \$30\.00\.$/)).toBeVisible();
    await user.click(await button("More seats"));
    expect(screen.getByText("$60.00 a month for 10 seats")).toBeVisible();
    await user.click(await button("Choose Team"));
    expect(await screen.findByRole("alert")).toHaveTextContent("You already have a plan");
    expect(api.sent).toContainEqual({
      request: "POST /v1/checkout",
      body: { plan: "team", seats: 10 },
    });
  });

  it("has no second trial", async () => {
    openPage("/account", { me: makeMe({ status: "canceled" }) });
    expect(await button("Choose Pro")).toBeVisible();
  });

  it("copies the test card", async () => {
    const { user } = openPage("/account");
    await user.click(await button("Copy card number"));
    expect(await button("Copied")).toBeVisible();
    expect(await navigator.clipboard.readText()).toBe("4242424242424242");
  });

  it("says when the browser doesn't allow copying", async () => {
    const { user } = openPage("/account");
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("Not allowed"));
    await user.click(await button("Copy card number"));
    expect(await button("Copying isn't allowed")).toBeVisible();
  });

  it("waits for Stripe after the payment", async () => {
    const { look } = openPage("/account?checkout=done");
    expect(await screen.findByText("Stripe is confirming your payment…")).toBeVisible();
    await look({ me: onTrial() });
    expect(await heading("You're trying Pro until 29 December")).toBeVisible();
  });

  it("doesn't wait when the visitor turned back", async () => {
    openPage("/account?checkout=stopped");
    expect(await heading("You're on the Free plan")).toBeVisible();
    expect(screen.queryByText("Stripe is confirming your payment…")).not.toBeInTheDocument();
  });

  describe("when Stripe is slow", () => {
    beforeEach(() => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
    });
    afterEach(() => {
      vi.useRealTimers();
    });

    it("says so", async () => {
      openPage("/account?checkout=done");
      await screen.findByText("Stripe is confirming your payment…");
      vi.advanceTimersByTime(31_000);
      expect(await screen.findByText("Stripe needs longer than usual…")).toBeVisible();
    });
  });
});

describe("another plan", () => {
  it("shows the exact price before the change", async () => {
    const { user, api } = openPage("/account/plan", { me: onPro() });
    api.give("POST /v1/subscription/preview", PREVIEW);
    api.give("POST /v1/subscription/change", {
      status: "done",
      plan: "team",
      seats: 10,
      payment_url: null,
    });
    await user.click(await button("More seats"));
    await user.click(await button("Change to Team"));
    expect(await screen.findByRole("heading", { name: "You pay $53.23 today" })).toHaveFocus();
    expect(
      screen.getByRole("row", { name: "Unused time on Pro after 01 Jan 2027 -$6.77" }),
    ).toBeVisible();
    const answer = api.hold("POST /v1/subscription/change");
    await user.click(await button("Pay $53.23 and change"));
    expect(await button("Paying…")).toHaveAttribute("aria-disabled", "true");
    answer();
    expect(await screen.findByText("Stripe is confirming Team with 10 seats…")).toBeVisible();
    expect(api.sent).toContainEqual({
      request: "POST /v1/subscription/preview",
      body: { plan: "team", seats: 10 },
    });
    expect(api.sent).toContainEqual({
      request: "POST /v1/subscription/change",
      body: { preview_id: PREVIEW.id },
    });
  });

  it("explains a credit and the end of a trial", async () => {
    const { user, api } = openPage("/account/plan", { me: onPro({ plan: "team", seats: 10 }) });
    const smaller = {
      ...PREVIEW,
      plan: "pro",
      seats: 1,
      due_today: 0,
      credit: 3387,
      ends_trial: true,
    };
    api.give("POST /v1/subscription/preview", smaller);
    await user.click(await button("Change to Pro"));
    expect(await screen.findByText(/\$33\.87 is left over/)).toHaveTextContent(
      "Your trial ends today.",
    );
    await user.click(await button("Go back"));
    expect(await button("Change to Pro")).toBeVisible();
    expect(screen.getByRole("heading", { level: 3, name: /^Pro/ })).toHaveFocus();
    await user.click(await button("Fewer seats"));
    expect(await button("Change seats")).toBeVisible();
  });

  it("adds a few cents to the next payment", async () => {
    const { user, api } = openPage("/account/plan", { me: onPro() });
    api.give("POST /v1/subscription/preview", { ...PREVIEW, due_today: 0, credit: -12 });
    await user.click(await button("Change to Team"));
    expect(await screen.findByRole("heading", { name: "You pay nothing today" })).toBeVisible();
    expect(screen.getByText(/^\$0\.12 comes on top of your next payment\./)).toBeVisible();
  });

  it("keeps the plan until the declined payment is paid", async () => {
    const { user, api, look } = openPage("/account/plan", { me: onPro() });
    api.give("POST /v1/subscription/preview", PREVIEW);
    api.give("POST /v1/subscription/change", {
      status: "payment_needed",
      plan: "team",
      seats: 10,
      payment_url: "https://invoice.stripe.com/i/test",
    });
    await user.click(await button("Change to Team"));
    await user.click(await button("Pay $53.23 and change"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Your card was declined");
    expect(screen.getByRole("link", { name: "Pay on Stripe's page" })).toHaveAttribute(
      "href",
      "https://invoice.stripe.com/i/test",
    );
    await look({ me: onPro({ plan: "team", seats: 10, version: 12 }) });
    expect(
      await screen.findByRole("heading", { name: /^Team.*10 seats.*Your plan$/ }),
    ).toBeVisible();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says when the price is out of date", async () => {
    const { user, api } = openPage("/account/plan", { me: onPro() });
    api.give("POST /v1/subscription/preview", PREVIEW);
    api.refuse("POST /v1/subscription/change", "preview-outdated", 409);
    await user.click(await button("Change to Team"));
    await user.click(await button("Pay $53.23 and change"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Something changed since this price was made",
    );
  });

  it("asks before it cancels", async () => {
    const { user, api } = openPage("/account/plan", { me: onPro() });
    api.give("POST /v1/subscription/cancel", { ends_at: RENEWS });
    await user.click(await button("Cancel Pro"));
    const dialog = within(await screen.findByRole("alertdialog", { name: "Cancel Pro?" }));
    expect(dialog.getByText(/until Friday, 29 January/)).toBeVisible();
    await user.click(dialog.getByRole("button", { name: "Cancel Pro" }));
    expect(await screen.findByText("Stripe is cancelling Pro…")).toBeVisible();
  });

  it.each([
    ["a month that isn't paid yet", TODAY, true],
    ["a month that is paid", RENEWS, false],
  ])("says before a cancellation whether %s is still billed", async (_, next, isBilled) => {
    const { user } = openPage("/account/plan", { me: onPro({ next_payment_at: next }) });
    await user.click(await button("Cancel Pro"));
    const dialog = await screen.findByRole("alertdialog", { name: "Cancel Pro?" });
    expect(dialog).toHaveTextContent("until Friday, 29 January");
    expect(dialog.textContent.includes("This month is still billed.")).toBe(isBilled);
  });

  it("keeps the question open while the plan is being cancelled", async () => {
    const { user, api } = openPage("/account/plan", { me: onPro() });
    api.give("POST /v1/subscription/cancel", { ends_at: RENEWS });
    const answer = api.hold("POST /v1/subscription/cancel");
    await user.click(await button("Cancel Pro"));
    const dialog = within(await screen.findByRole("alertdialog"));
    await user.click(dialog.getByRole("button", { name: "Cancel Pro" }));
    await user.click(dialog.getByRole("button", { name: "Keep Pro" }));
    await user.keyboard("{Escape}");
    expect(dialog.getByRole("button", { name: "Cancelling…" })).toBeVisible();
    answer();
    expect(await screen.findByText("Stripe is cancelling Pro…")).toBeVisible();
  });

  describe("when Stripe's message is there before the page has looked", () => {
    it("goes back to the account after a cancellation", async () => {
      const { user, api } = openPage("/account/plan", { me: onPro() });
      const me = onPro({ ends_at: RENEWS, version: 9 });
      api.give("POST /v1/subscription/cancel", { ends_at: RENEWS }, { me });
      await user.click(await button("Cancel Pro"));
      const dialog = within(await screen.findByRole("alertdialog"));
      await user.click(dialog.getByRole("button", { name: "Cancel Pro" }));
      expect(await heading("Your Pro plan ends on 29 January")).toBeVisible();
      expect(await screen.findByRole("link", { name: "Change plan" })).toBeVisible();
      expect(screen.queryByText("Stripe is cancelling Pro…")).not.toBeInTheDocument();
    });

    it("goes back to the account after a change", async () => {
      const { user, api } = openPage("/account/plan", { me: onPro() });
      const team = { plan: "team", seats: 10 } as const;
      const answer = { ...team, status: "done", payment_url: null };
      api.give("POST /v1/subscription/preview", PREVIEW);
      api.give("POST /v1/subscription/change", answer, { me: onPro({ ...team, version: 9 }) });
      await user.click(await button("Change to Team"));
      await user.click(await button("Pay $53.23 and change"));
      expect(await heading("You're on Team with 10 seats")).toBeVisible();
      expect(await screen.findByRole("link", { name: "Change plan" })).toBeVisible();
      expect(screen.queryByText(/^Stripe is confirming Team/)).not.toBeInTheDocument();
    });
  });

  it("does nothing when the visitor keeps the plan", async () => {
    const { user, api } = openPage("/account/plan", { me: onPro() });
    await user.click(await button("Cancel Pro"));
    const dialog = within(await screen.findByRole("alertdialog"));
    await user.click(dialog.getByRole("button", { name: "Keep Pro" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument());
    expect(api.sent.map(({ request }) => request)).not.toContain("POST /v1/subscription/cancel");
  });

  it.each([
    ["is late", isLate(), "Fix your card before you change your plan."],
    [
      "was cancelled",
      onPro({ ends_at: RENEWS }),
      "Undo the cancellation first, then you can change it.",
    ],
  ])("has no buttons when the plan %s", async (_, me, reason) => {
    openPage("/account/plan", { me });
    expect(await screen.findByText(reason, { exact: false })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Change to Team" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel Pro" })).not.toBeInTheDocument();
  });
});

it("knows which addresses don't exist", async () => {
  openPage("/nothing");
  expect(await heading("There's no page here")).toBeVisible();
});
