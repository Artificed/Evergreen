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
const ended = makeState(makeSubscription({ status: "canceled" }), { plan: "free" });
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
    ["more seats", team, biggerTeam, paid(3000), "Team went from 5 to 10 seats", "10 seats"],
    ["a cancellation", pro, ending, {}, "Pro was set to end on 29 January", "Cancelled"],
    ["a change of mind", ending, pro, {}, "The cancellation was undone", "Kept"],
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
  it("lists what the customer notices", () => {
    expect(describeEntry(makeEntry("", FREE_STATE, team))?.changes).toEqual([
      "Plan from Free to Team",
      "Projects from 3 to unlimited",
      "Analytics, API access and Export on",
    ]);
    expect(describeEntry(makeEntry("", team, pro))?.changes).toEqual([
      "Plan from Team to Pro",
      "Projects from unlimited to 50",
      "API access off",
    ]);
  });

  it("names the warning and read only", () => {
    expect(describeEntry(makeEntry("", pro, late))?.changes).toEqual(["Warning on"]);
    expect(describeEntry(makeEntry("", late, readOnly))?.changes).toEqual(["Read only on"]);
    expect(describeEntry(makeEntry("", readOnly, pro))?.changes).toEqual([
      "Read only off",
      "Warning off",
    ]);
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
      changes: ["Plan from Pro to Team", "Projects from 50 to unlimited", "API access on"],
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
