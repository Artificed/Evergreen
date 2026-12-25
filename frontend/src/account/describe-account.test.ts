import { describe, expect, it } from "vitest";
import { describeAccount, describeCustomer, describePlanPage } from "@/account/describe-account";
import {
  isLate,
  isReadOnly,
  makeMe,
  onPro,
  onTrial,
  RENEWS,
  TODAY,
  TRIAL_ENDS,
} from "@/testing/fixtures";

describe("the sentence about the account", () => {
  it.each([
    ["a new account", makeMe(), "quiet", "You're on the Free plan", "On the Free plan"],
    [
      "a trial",
      onTrial(),
      "good",
      "You're trying Pro until 29 December",
      "Trying Pro until 29 December",
    ],
    [
      "a trial that was cancelled",
      onTrial({ ends_at: TRIAL_ENDS }),
      "quiet",
      "Your Pro trial ends on 29 December",
      "The Pro trial ends on 29 December",
    ],
    ["Pro", onPro(), "good", "You're on Pro", "On Pro"],
    [
      "Team",
      onPro({ plan: "team", seats: 10 }),
      "good",
      "You're on Team with 10 seats",
      "On Team with 10 seats",
    ],
    [
      "a cancelled plan",
      onPro({ ends_at: RENEWS, next_payment_at: null }),
      "quiet",
      "Your Pro plan ends on 29 January",
      "The Pro plan ends on 29 January",
    ],
    ["a late payment", isLate(), "bad", "Your payment failed", "The payment failed"],
    [
      "a payment that is too late",
      isReadOnly(),
      "bad",
      "Your account is read only",
      "The account is read only",
    ],
    [
      "a plan that is over",
      makeMe({ status: "canceled" }),
      "quiet",
      "Your plan has ended",
      "The plan has ended",
    ],
    [
      "a first payment that failed",
      makeMe({ status: "incomplete" }),
      "bad",
      "Your first payment didn't go through",
      "The first payment didn't go through",
    ],
  ])("knows %s", (_, me, tone, title, titleForOperators) => {
    expect(describeAccount(me)).toMatchObject({ tone, title });
    const forOperators = describeCustomer(me);
    expect(forOperators).toMatchObject({ tone, title: titleForOperators });
    expect(`${forOperators.title} ${forOperators.text}`).not.toMatch(/\byou/i);
  });

  it("says what comes next", () => {
    expect(describeAccount(onTrial()).text).toBe(
      "After that it costs $10.00 a month, unless you cancel before.",
    );
    expect(describeAccount(onPro({ plan: "team", seats: 10 })).text).toBe(
      "It costs $60.00 a month. The next payment is on Friday, 29 January.",
    );
    expect(describeAccount(onPro({ next_payment_at: null })).text).toBe("It costs $10.00 a month.");
    expect(describeAccount(isLate()).text).toBe(
      "You keep everything in Pro until Friday, 5 February. If your card isn't fixed by then, you can still see everything but not change it.",
    );
  });

  it.each([
    ["covers", 4992, 0, "Your credit of $49.92 covers the next payment on Friday, 29 January."],
    [
      "lowers",
      500,
      500,
      "Your credit of $5.00 lowers the next payment on Friday, 29 January to $5.00.",
    ],
  ])("says when a credit %s the next payment", (_, credit, amount, text) => {
    const me = onPro({ credit, next_payment_amount: amount });
    expect(describeAccount(me).text).toBe(`It costs $10.00 a month. ${text}`);
    expect(describeCustomer(me).text).toBe(
      `This customer pays $10.00 a month. ${text.replace("Your", "The")}`,
    );
  });

  it("says what is left of the credit after the end", () => {
    const me = makeMe({ status: "canceled", credit: 3992 });
    const left = / A credit of \$39\.92 is left for the next plan\.$/;
    expect(describeAccount(me).text).toMatch(left);
    expect(describeCustomer(me).text).toMatch(left);
    expect(describeAccount(makeMe({ status: "canceled" })).text).not.toContain("credit");
  });

  it("says that a month that started is billed after a cancellation too", () => {
    const me = onPro({ ends_at: RENEWS, next_payment_at: TODAY });
    expect(describeAccount(me).text).toMatch(/ This month is still billed\.$/);
    expect(describeCustomer(me).text).toMatch(/ This month is still billed\.$/);
    const paid = onPro({ ends_at: RENEWS, next_payment_at: null });
    expect(describeAccount(paid).text).not.toContain("still billed");
  });

  it("has the price and the days for an operator too", () => {
    expect(describeCustomer(onPro()).text).toBe(
      "This customer pays $10.00 a month. The next payment is on Friday, 29 January.",
    );
    expect(describeCustomer(isLate()).text).toContain("until Friday, 5 February");
  });
});

describe("the sentence above the plans", () => {
  it.each([
    [
      "the plan and its price",
      onPro(),
      "You're on Pro. It costs $10.00 a month. The next payment is on Friday, 29 January.",
    ],
    [
      "that a late payment comes first",
      isLate(),
      "Your payment failed. Fix your card before you change your plan.",
    ],
    [
      "that a cancelled plan has to stay first",
      onPro({ ends_at: RENEWS }),
      "Your Pro plan ends on 29 January. Undo the cancellation first, then you can change it.",
    ],
  ])("says %s", (_, me, text) => {
    expect(describePlanPage(me)).toEqual({ tone: "good", title: "Change plan", text });
  });
});
