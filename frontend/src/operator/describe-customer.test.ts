import { expect, it } from "vitest";
import { describePlan, describeWorkflow } from "@/operator/describe-customer";
import {
  isLate,
  isReadOnly,
  makeMe,
  makeWorkflow,
  onPro,
  onTrial,
  summaryOf,
} from "@/testing/fixtures";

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
