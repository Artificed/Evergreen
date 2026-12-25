import { describe, expect, it } from "vitest";
import {
  FAILED,
  FREE_STATE,
  GRACE_ENDS,
  makeCorrection,
  makeEntry,
  makeInvoice,
  makeOwnStep,
  makeState,
  makeSubscription,
  REMINDED,
  RENEWS,
  TRIAL_ENDS,
} from "@/testing/fixtures";
import { describeEntry } from "@/timeline/describe-entry";
import { OWN_STEPS } from "@/timeline/own-steps";

const pro = makeState(makeSubscription());
const trial = makeState(makeSubscription({ status: "trialing", trial_end: TRIAL_ENDS }));
const team = makeState(makeSubscription({ plan: "team", seats: 5 }));
const biggerTeam = makeState(makeSubscription({ plan: "team", seats: 10 }));
const ending = makeState(makeSubscription({ cancel_at: RENEWS }));
const ended = makeState(makeSubscription({ status: "canceled", cancel_at: RENEWS }), {
  plan: "free",
});
const overdue = makeSubscription({
  status: "past_due",
  late_invoice: { id: "in_1", finalized_at: FAILED },
});
const late = makeState(overdue, { banner: "payment_failed", valid_until: GRACE_ENDS });
const readOnly = makeState(overdue, { banner: "read_only", read_only: true });
const unpaid = makeState(
  makeSubscription({
    status: "canceled",
    cancel_reason: "payment_failed",
    ended_at: "2027-02-12T14:50:20Z",
  }),
  { plan: "free" },
);
const paid = (cents: number) => ({ invoices: [makeInvoice({ amount_paid: cents, total: cents })] });
const open = { invoices: [makeInvoice({ status: "open", amount_paid: 0 })] };
const refunded = { invoices: [makeInvoice({ refunded: 400 })] };
const credited = (total: number, reason = "subscription_cycle") => ({
  invoices: [makeInvoice({ amount_due: 0, amount_paid: 0, reason, total })],
});

describe("what an event means", () => {
  it.each([
    ["a trial", FREE_STATE, trial, {}, "The Pro trial started", "Trial started"],
    [
      "a paid start",
      FREE_STATE,
      team,
      paid(3000),
      "Team started with a payment of $30.00",
      "Team started",
    ],
    ["a start without an invoice", FREE_STATE, team, {}, "Team started", "Team started"],
    [
      "the end of a trial",
      trial,
      pro,
      paid(1000),
      "The trial ended and $10.00 was paid",
      "Paid $10.00",
    ],
    [
      "the end of a trial before its payment",
      trial,
      makeState(makeSubscription({ due_invoice: { amount_due: 1000, charged_at: RENEWS } })),
      {},
      "The trial ended and $10.00 is due",
      "Trial ended",
    ],
    ["the end of a trial without a payment", trial, pro, {}, "The trial ended", "Trial ended"],
    ["a renewal", pro, pro, paid(1000), "$10.00 was paid for Pro", "Paid $10.00"],
    ["a bigger plan", pro, team, paid(2323), "Pro changed to Team for $23.23", "Changed to Team"],
    ["a smaller plan", team, pro, {}, "Team changed to Pro", "Changed to Pro"],
    [
      "a credit for the unused days",
      team,
      pro,
      credited(-1992),
      "Team changed to Pro and left a credit of $19.92",
      "Changed to Pro",
    ],
    [
      "a month that the credit paid",
      pro,
      pro,
      credited(1000),
      "The credit paid $10.00 for Pro",
      "Paid by credit",
    ],
    [
      "a credit that was used up for a failing payment",
      pro,
      pro,
      credited(1992, "manual"),
      "The credit of $19.92 was used up",
      "Credit used up",
    ],
    ["more seats", team, biggerTeam, paid(3000), "Team went from 5 to 10 seats", "10 seats"],
    [
      "fewer seats",
      biggerTeam,
      team,
      credited(-3000),
      "Team went from 10 to 5 seats and left a credit of $30.00",
      "5 seats",
    ],
    ["a cancellation", pro, ending, {}, "Pro was set to end on 29 January", "Cancelled"],
    ["a change of mind", ending, pro, {}, "The cancellation was undone", "Cancellation undone"],
    ["the end", ending, ended, {}, "Pro ended", "Pro ended"],
    ["a failed payment", pro, late, open, "The payment of $10.00 failed", "Not paid"],
    [
      "a failed payment without its invoice",
      pro,
      late,
      {},
      "The payment for Pro failed",
      "Not paid",
    ],
    ["a late payment", late, pro, paid(1000), "The late payment of $10.00 arrived", "Paid late"],
    ["a late payment without its invoice", late, pro, {}, "The late payment arrived", "Paid late"],
    ["the end of the 7 days", late, readOnly, {}, "The account became read only", "Read only"],
    [
      "a plan that was never paid",
      readOnly,
      unpaid,
      {},
      "Pro ended, because it wasn't paid",
      "Pro ended",
    ],
    ["a refund", pro, pro, refunded, "$4.00 went back to the card", "Refunded $4.00"],
    [
      "a refund after the end",
      unpaid,
      unpaid,
      refunded,
      "$4.00 went back to the card",
      "Refunded $4.00",
    ],
  ])("knows %s", (_, before, after, changes, title, label) => {
    const entry = makeEntry("customer.subscription.updated", before, after, changes);
    expect(describeEntry(entry)).toMatchObject({ title, label });
  });

  it("knows a declined card that left the plan as it was", () => {
    const declined = describeEntry(makeEntry("invoice.payment_failed", pro));
    expect(declined).toMatchObject({
      tone: "bad",
      title: "The card was declined",
      text: "Pro stays as it was, because the change wasn't paid.",
    });
  });

  it("knows features that Stripe confirms after the change of the plan", () => {
    const type = "entitlements.active_entitlement_summary.updated";
    const waiting = makeState(trial.subscription, { features: [] });
    const almost = makeState(team.subscription, { features: ["analytics", "export"] });
    expect(describeEntry(makeEntry(type, almost, team))).toMatchObject({
      tone: "good",
      title: "API access was turned on",
      label: null,
      changes: ["API access on"],
    });
    expect(describeEntry(makeEntry(type, waiting, trial))).toMatchObject({
      title: "Analytics and Export were turned on",
    });
    expect(describeEntry(makeEntry(type, team, almost))).toMatchObject({
      tone: "quiet",
      title: "API access was turned off",
      changes: ["API access off"],
    });
  });

  it("stays quiet when nothing changed", () => {
    expect(describeEntry(makeEntry("customer.updated", pro))).toBeNull();
    expect(describeEntry(makeEntry("customer.updated", FREE_STATE))).toBeNull();
    expect(describeEntry(makeEntry("invoice.payment_failed", late))).toBeNull();
  });
});

describe("what changed", () => {
  const changesOf = (...entry: Parameters<typeof makeEntry>) =>
    describeEntry(makeEntry(...entry))?.changes;

  it("lists what the customer notices", () => {
    expect(changesOf("", FREE_STATE, team)).toEqual([
      "Plan from Free to Team with 5 seats",
      "Projects from 3 to unlimited",
      "Analytics, API access and Export on",
    ]);
    expect(changesOf("", team, pro)).toEqual([
      "Plan from Team with 5 seats to Pro",
      "Projects from unlimited to 50",
      "API access off",
    ]);
    expect(changesOf("", team, biggerTeam)).toEqual(["Seats from 5 to 10"]);
  });

  it("names the warning and read only", () => {
    expect(changesOf("", pro, late)).toEqual(["Warning on"]);
    expect(changesOf("", late, readOnly)).toEqual(["Read only on"]);
    expect(changesOf("", readOnly, pro)).toEqual(["Read only off", "Warning off"]);
  });

  it("knows when a plan ends, and that it goes on", () => {
    expect(changesOf("", pro, ending)).toEqual(["Ends on 29 January"]);
    expect(changesOf("", ending, pro)).toEqual(["Goes on after 29 January"]);
    expect(changesOf("", ending, ended)).not.toContainEqual(expect.stringMatching(/ on /));
    expect(changesOf("", ended, pro)).not.toContainEqual(expect.stringMatching(/^Goes on/));
  });

  it.each([
    ["a start", FREE_STATE, pro],
    ["the end of a trial", trial, pro],
    ["a renewal", pro, pro],
    ["more seats", team, biggerTeam],
    ["a late payment", late, pro],
  ])("knows how long %s is paid", (_, before, after) => {
    for (const invoices of [paid(1000), credited(1000)]) {
      expect(changesOf("invoice.paid", before, after, invoices)).toContain("Paid until 29 January");
    }
  });

  it("names the end of a trial that isn't paid yet", () => {
    expect(changesOf("customer.subscription.updated", trial, pro)).toEqual(["Trial over"]);
    expect(changesOf("invoice.paid", trial, pro, paid(1000))).toEqual(["Paid until 29 January"]);
  });

  it("knows how much credit was used up", () => {
    expect(changesOf("invoice.paid", pro, pro, credited(1992, "manual"))).toEqual([
      "Credit from $19.92 to $0.00",
    ]);
  });

  it("lists nothing for a refund or a declined card", () => {
    expect(changesOf("charge.refunded", pro, pro, refunded)).toEqual([]);
    expect(changesOf("charge.refunded", unpaid, unpaid, refunded)).toEqual([]);
    expect(changesOf("invoice.payment_failed", pro)).toEqual([]);
  });
});

describe("when it happened", () => {
  const landed = { at: "2027-02-20T10:00:00Z" };

  it.each([
    ["a payment", pro, pro, [makeInvoice({ paid_at: TRIAL_ENDS })], TRIAL_ENDS],
    ["a late payment", late, pro, [makeInvoice({ paid_at: REMINDED })], REMINDED],
    ["a failed payment", pro, late, [], FAILED],
    ["the end of the 7 days", late, readOnly, [], GRACE_ENDS],
    ["the end of a cancelled plan", ending, FREE_STATE, [], RENEWS],
    ["the end of an unpaid plan", readOnly, unpaid, [], "2027-02-12T14:50:20Z"],
    ["a change of the plan", pro, team, [], landed.at],
  ])("knows the moment of %s", (_, before, after, invoices, at) => {
    const entry = makeEntry("test_helpers.test_clock.ready", before, after, {
      ...landed,
      invoices,
    });
    expect(describeEntry(entry)?.at).toBe(at);
  });
});

describe("what a comparison with Stripe found", () => {
  it("tells what was missed", () => {
    expect(describeEntry(makeCorrection(pro, team))).toMatchObject({
      title: "Pro changed to Team",
      text: "A comparison with Stripe found this.",
      changes: [
        "Plan from Pro to Team with 5 seats",
        "Projects from 50 to unlimited",
        "API access on",
      ],
    });
  });

  it("says that something was fixed when the account itself was right", () => {
    expect(describeEntry(makeCorrection(pro))).toMatchObject({
      tone: "quiet",
      title: "A comparison with Stripe fixed the account",
      changes: [],
    });
  });
});

describe("what Evergreen did by itself", () => {
  it.each(Object.keys(OWN_STEPS))("knows %s", (type) => {
    const summary = describeEntry(makeOwnStep(type, pro, REMINDED));
    expect(summary).toMatchObject({ tone: "quiet", at: REMINDED, changes: [] });
  });

  it("stays quiet about a step it doesn't know", () => {
    expect(describeEntry(makeOwnStep("email.something_new", pro, REMINDED))).toBeNull();
  });
});
