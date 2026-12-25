import { describe, expect, it } from "vitest";
import { describeInvoice } from "@/account/describe-invoice";
import { makeInvoice } from "@/testing/fixtures";

describe("an invoice in the list", () => {
  it.each([
    ["a payment", {}, "$10.00", "Paid"],
    ["a trial", { total: 0, amount_due: 0, amount_paid: 0 }, "$0.00", "Paid"],
    [
      "a payment that a credit lowered",
      { total: 1000, amount_due: 600, amount_paid: 600 },
      "$6.00",
      "Paid",
    ],
    [
      "a payment from the credit",
      { total: 1000, amount_due: 0, amount_paid: 0 },
      "$10.00",
      "Paid by credit",
    ],
    [
      "an amount that comes on top of the next payment",
      { total: 49, amount_due: 0, amount_paid: 0 },
      "$0.00",
      "Paid",
    ],
    ["a smaller plan", { total: -4992, amount_due: 0, amount_paid: 0 }, "$49.92", "Credit"],
    [
      "a change that was declined",
      { status: "open", total: 4832, amount_due: 1840, amount_paid: 0 },
      "$18.40",
      "Not paid",
    ],
    ["a payment that went back", { refunded: 1000 }, "$10.00", "Refunded"],
    ["a payment that partly went back", { refunded: 400 }, "$10.00", "Partly refunded"],
    ["an invoice that was never paid", { status: "uncollectible" }, "$10.00", "Given up"],
    ["an invoice that was withdrawn", { status: "void" }, "$10.00", "Cancelled"],
  ] as const)("shows %s", (_, changes, amount, status) => {
    expect(describeInvoice(makeInvoice(changes))).toEqual({ amount, status });
  });
});
