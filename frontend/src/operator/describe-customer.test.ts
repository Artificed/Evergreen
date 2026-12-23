import { describe, expect, it } from "vitest";
import { describeCustomer, describePlan, describeWorkflow } from "@/operator/describe-customer";
import {
  isLate,
  isReadOnly,
  makeMe,
  makeWorkflow,
  onPro,
  onTrial,
  RENEWS,
  summaryOf,
  TRIAL_ENDS,
} from "@/testing/fixtures";

describe("the sentence about a customer", () => {
  it.each([
    ["a new account", makeMe(), "quiet", "On the Free plan"],
    ["a trial", onTrial(), "good", "Trying Pro until 29 December"],
    [
      "a trial that was cancelled",
      onTrial({ ends_at: TRIAL_ENDS }),
      "quiet",
      "The Pro trial ends on 29 December",
    ],
    ["Team", onPro({ plan: "team", seats: 10 }), "good", "On Team with 10 seats"],
    [
      "a cancelled plan",
      onPro({ ends_at: RENEWS, next_payment_at: null }),
      "quiet",
      "The Pro plan ends on 29 January",
    ],
    ["a late payment", isLate(), "bad", "The payment failed"],
    ["a payment that is too late", isReadOnly(), "bad", "The account is read only"],
    ["a plan that is over", makeMe({ status: "canceled" }), "quiet", "The plan has ended"],
    [
      "a first payment that failed",
      makeMe({ status: "incomplete" }),
      "bad",
      "The first payment didn't go through",
    ],
  ])("knows %s", (_, me, tone, title) => {
    const summary = describeCustomer(me);
    expect(summary).toMatchObject({ tone, title });
    expect(`${summary.title} ${summary.text}`).not.toMatch(/\byou/i);
  });

  it("has the price and the days", () => {
    expect(describeCustomer(onPro()).text).toBe(
      "This customer pays $10.00 a month. The next payment is on Friday, 29 January.",
    );
    expect(describeCustomer(isLate()).text).toContain("until Friday, 5 February");
  });
});

it.each([
  [makeMe(), "Free"],
  [onTrial(), "Pro, trial"],
  [onPro({ plan: "team" }), "Team"],
  [isLate(), "Pro, payment late"],
  [isReadOnly(), "Pro, read only"],
])("has a short name for the plan in the list", (me, name) => {
  expect(describePlan(summaryOf(me))).toBe(name);
});

it.each([
  [{ next_step: "first_email", due_at: null } as const, "Sends the first email"],
  [
    { next_step: "reminder", due_at: "2027-02-01T14:50:20Z" } as const,
    "Sends a reminder on Monday, 1 February",
  ],
  [{}, "Sends the last email on Friday, 5 February"],
  [{ next_step: null, due_at: null }, "Running"],
  [{ status: "succeeded" } as const, "Finished"],
  [{ status: "timed_out" } as const, "Stopped by an error"],
])("says what a workflow does next", (changes, text) => {
  expect(describeWorkflow(makeWorkflow(changes))).toBe(text);
});
