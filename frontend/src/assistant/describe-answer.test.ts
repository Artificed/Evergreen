import { describe, expect, it } from "vitest";
import { describeAnswer, linkInvoices } from "@/assistant/describe-answer";
import { makeInvoice, makeQuestion } from "@/testing/fixtures";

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
      "The assistant couldn't answer this. Try it again in a moment, or ask a person.",
    ],
  ])("%s", (_, question, text) => {
    expect(describeAnswer(question)).toBe(text);
  });
});
