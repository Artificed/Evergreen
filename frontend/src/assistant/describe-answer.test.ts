import { describe, expect, it } from "vitest";
import {
  describeAnswer,
  describeRefund,
  linkInvoices,
  nameRefund,
  whyNoAnswer,
} from "@/assistant/describe-answer";
import { makeInvoice, makeQuestion, makeRefund, TRIAL_ENDS } from "@/testing/fixtures";

const PAGE = "https://invoice.stripe.com/i/2";

describe("invoices in an answer", () => {
  const invoices = [
    makeInvoice({ id: "in_2", number: "EVG-0002", page_url: PAGE }),
    makeInvoice({ id: "in_1", number: "EVG-0001", page_url: null }),
  ];

  it("link to their page", () => {
    expect(linkInvoices("Invoice EVG-0002 was paid.", invoices)).toEqual([
      { text: "Invoice ", page: null },
      { text: "EVG-0002", page: PAGE },
      { text: " was paid.", page: null },
    ]);
  });

  it("stay plain text without a page of their own", () => {
    const pages = linkInvoices("EVG-0001 and EVG-0009", invoices).map(({ page }) => page);
    expect(pages).toEqual([null, null, null]);
  });

  it("change nothing in an answer without a number", () => {
    const text = "Pro costs $10.00 a month until 29 January 2027.";
    expect(linkInvoices(text, invoices)).toEqual([{ text, page: null }]);
  });
});

describe("an answer", () => {
  it.each([
    ["is shown as it is", makeQuestion({ answer: "It costs $10.00." }), "It costs $10.00."],
    [
      "says what the assistant is for when it was blocked",
      makeQuestion({ state: "blocked", answer: null }),
      "I can only help with questions about your plan, invoices and payments.",
    ],
    [
      "says what to do when it failed",
      makeQuestion({ state: "failed", answer: null }),
      "The assistant couldn't answer this. Try it again in a moment.",
    ],
    [
      "says when the budget of the day is used up",
      makeQuestion({ state: "no_budget", answer: null }),
      "The assistant has used up its budget for today and is back tomorrow.",
    ],
  ])("%s", (_, question, text) => {
    expect(describeAnswer(question)).toBe(text);
  });
});

describe("a question without an answer", () => {
  it.each([
    ["failed", "The assistant couldn't answer this."],
    ["blocked", "The assistant didn't answer, because this looked like an attack."],
    ["no_budget", "The assistant didn't answer, because its budget for the day was used up."],
  ] as const)("tells an operator why (%s)", (state, text) => {
    expect(whyNoAnswer(makeQuestion({ state, answer: null }))).toBe(text);
  });
});

describe("a refund", () => {
  it("has the amount and the invoice in its name", () => {
    expect(nameRefund(makeRefund({ amount: 5323 }))).toBe("Refund of $53.23 for invoice EVG-0002");
    expect(nameRefund(makeRefund({ number: null }))).toBe("Refund of $10.00");
  });

  it.each([
    ["waiting", null, "Waiting for approval."],
    ["approved", TRIAL_ENDS, "Approved on 29 December. The money is on its way back."],
    ["refunded", TRIAL_ENDS, "Approved on 29 December. The money went back to your card."],
    ["rejected", TRIAL_ENDS, "Rejected on 29 December."],
    ["rejected", null, "Rejected."],
  ] as const)("that is %s says so (decided at %s)", (state, decided_at, text) => {
    expect(describeRefund(makeRefund({ state, decided_at }))).toBe(text);
  });
});
