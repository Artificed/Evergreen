import { screen } from "@testing-library/dom";
import { describe, expect, it } from "vitest";
import { createApp } from "vue";
import {
  makeCorrection,
  makeEntry,
  makeInvoice,
  makeOwnStep,
  makeState,
  makeSubscription,
  REMINDED,
} from "@/testing/fixtures";
import { mount } from "@/testing/mount";
import { describeEntries } from "@/timeline/entries";
import EventLedger from "@/timeline/event-ledger.vue";

const pro = makeState(makeSubscription());
const late = makeState(makeSubscription({ status: "past_due" }), { banner: "payment_failed" });
const refund = { invoices: [makeInvoice({ refunded: 1000 })] };

const textsOf = (role: string) =>
  screen.queryAllByRole(role).map(({ textContent }) => textContent.trim());

describe("the columns of the ledger", () => {
  it.each([
    [
      "an event from Stripe",
      makeEntry("invoice.payment_failed", pro, late, { tries: 2 }),
      ["Stripe sent", "Changes"],
      ["invoice.payment_failed, after 2 tries", "Warning on"],
    ],
    [
      "an event that changed nothing for the customer",
      makeEntry("charge.refunded", pro, pro, refund),
      ["Stripe sent", "Changes"],
      ["charge.refunded", "No change"],
    ],
    ["an email", makeOwnStep("late_payment.reminder", late, REMINDED), [], []],
    ["a correction", makeCorrection(pro, late), ["Changes"], ["Warning on"]],
    ["a correction behind the scenes", makeCorrection(pro), [], []],
  ])("are right for %s", (_, entry, terms, definitions) => {
    mount(createApp(EventLedger, { entries: describeEntries([entry]) }));
    expect(screen.getByRole("article")).toBeVisible();
    expect(textsOf("term")).toEqual(terms);
    expect(textsOf("definition")).toEqual(definitions);
  });
});
