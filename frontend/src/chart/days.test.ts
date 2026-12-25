import { describe, expect, it } from "vitest";
import type { Me, TimelineEntry } from "@/api/queries";
import { describeDay, describeStretch, layOutDays, toDate, toDay } from "@/chart/days";
import {
  isLate,
  isReadOnly,
  makeCorrection,
  makeEntry,
  makeInvoice,
  makeMe,
  makeState,
  makeSubscription,
  onPro,
  onTrial,
  RENEWS,
  TODAY,
  TRIAL_ENDS,
} from "@/testing/fixtures";
import { lateEntries, paidEntries, readOnlyEntries, trialEntries } from "@/testing/story";
import { describeEntries } from "@/timeline/entries";

const short = (day: number) => toDate(day).toISOString().slice(5, 10);

const daysOf = (me: Me, entries: readonly TimelineEntry[]) =>
  layOutDays(me, describeEntries(entries));

const stretchesOf = (me: Me, entries: readonly TimelineEntry[]) =>
  daysOf(me, entries).stretches.map(({ from, late, level, note }) =>
    [short(from), level, note, late && "late"].filter(Boolean).join(" "),
  );

const marksOf = (me: Me, entries: readonly TimelineEntry[]) =>
  daysOf(me, entries).marks.map(({ day, label, planned }) => [short(day), label, planned]);

describe("the access on each day", () => {
  it("is Free for a new account", () => {
    expect(stretchesOf(makeMe(), [])).toEqual(["11-07 free"]);
  });

  it("goes from the trial to the paid plan", () => {
    expect(stretchesOf(onTrial(), trialEntries)).toEqual([
      "11-07 free",
      "12-22 pro Free trial",
      "12-29 pro $10.00 a month",
    ]);
  });

  it("shows the days until a late payment makes it read only", () => {
    expect(stretchesOf(isLate(), lateEntries)).toEqual([
      "11-07 free",
      "12-22 pro Free trial",
      "12-29 pro $10.00 a month",
      "01-29 pro Payment late late",
      "02-05 read_only Read only late",
    ]);
  });

  it("plans the seven days after a payment that will fail", () => {
    const failing = { next_payment_fails: true };
    expect(stretchesOf(onTrial(failing), trialEntries)).toEqual([
      "11-07 free",
      "12-22 pro Free trial",
      "12-29 pro Payment late late",
      "01-05 read_only Read only late",
    ]);
    expect(stretchesOf(onPro({ ...failing, now: TRIAL_ENDS }), paidEntries).slice(2)).toEqual([
      "12-29 pro $10.00 a month",
      "01-29 pro Payment late late",
      "02-05 read_only Read only late",
    ]);
  });

  it("becomes read only after seven days without an event", () => {
    const me = isReadOnly({ now: "2027-02-10T10:00:00Z" });
    expect(stretchesOf(me, lateEntries).slice(3)).toEqual([
      "01-29 pro Payment late late",
      "02-05 read_only Read only late",
    ]);
  });

  it("uses the day it happened when everything arrives at once", () => {
    expect(stretchesOf(isReadOnly(), readOnlyEntries)).toEqual([
      "11-07 free",
      "12-22 pro Free trial",
      "12-29 pro $10.00 a month",
      "01-29 pro Payment late late",
      "02-05 read_only Read only late",
    ]);
  });

  it("uses the newest event of a day", () => {
    const [trial, pro] = [
      makeState(makeSubscription({ status: "trialing" })),
      makeState(makeSubscription()),
    ];
    const landed = "2027-01-03T10:00:00Z";
    const early = makeEntry("customer.subscription.trial_will_end", trial, trial, { at: landed });
    const paid = makeEntry("invoice.paid", trial, pro, {
      at: landed,
      invoices: [makeInvoice({ paid_at: TRIAL_ENDS })],
    });
    const me = onPro({ now: "2027-01-05T10:00:00Z", expires_at: "2026-12-23T13:50:20Z" });
    expect(stretchesOf(me, [paid, early])).toEqual(["11-07 free", "12-29 pro $10.00 a month"]);
  });

  it("ends with Free after a cancellation", () => {
    const ending = makeState(makeSubscription({ cancel_at: RENEWS }));
    const entries = [makeEntry("customer.subscription.updated", ending)];
    const stretches = ["11-07 free", "12-22 pro $10.00 a month", "01-29 free"];
    const me = onPro({ ends_at: RENEWS, next_payment_at: null });
    expect(stretchesOf(me, entries)).toEqual(stretches);
    const later = makeMe({ now: "2027-02-01T10:00:00Z", status: "canceled" });
    expect(stretchesOf(later, entries)).toEqual(stretches);
  });

  it("uses what a comparison with Stripe found", () => {
    const [free, pro] = [makeState(null), makeState(makeSubscription())];
    const me = onPro({ now: RENEWS });
    expect(stretchesOf(me, [makeCorrection(free, pro)])).toEqual([
      "11-07 free",
      "12-22 pro $10.00 a month",
    ]);
    expect(marksOf(me, [makeCorrection(pro)])[0]).toEqual(["12-22", "Fixed", false]);
  });

  it("has a new price when seats are added", () => {
    const teamOf = (seats: number) => makeState(makeSubscription({ plan: "team", seats }));
    const entries = [
      makeEntry("customer.subscription.updated", teamOf(5), teamOf(10), { at: RENEWS }),
      makeEntry("customer.subscription.created", teamOf(5)),
    ];
    const me = onPro({ plan: "team", seats: 10, now: RENEWS });
    expect(stretchesOf(me, entries)).toEqual([
      "11-07 free",
      "12-22 team $30.00 a month",
      "01-29 team $60.00 a month",
    ]);
  });

  it("begins before the oldest event of an account without an end", () => {
    const me = onPro({ expires_at: null, now: TRIAL_ENDS });
    expect(stretchesOf(me, paidEntries)[0]).toBe("11-07 free");
    expect(stretchesOf(makeMe({ expires_at: null }), [])[0]).toBe("11-07 free");
  });
});

describe("the marks", () => {
  it("shows what happened and the next payment", () => {
    expect(marksOf(onTrial(), trialEntries)).toEqual([
      ["12-22", "Trial started", false],
      ["12-29", "Next payment", true],
    ]);
  });

  it("counts what else happened on the day of the next payment", () => {
    const trial = makeState(makeSubscription({ status: "trialing" }));
    const pro = makeState(makeSubscription());
    const ended = makeEntry("customer.subscription.updated", trial, pro, { at: TRIAL_ENDS });
    const me = onPro({ now: TRIAL_ENDS, next_payment_at: TRIAL_ENDS });
    expect(daysOf(me, [ended]).marks).toMatchObject([{ label: "Next payment", more: 1 }]);
  });

  it("warns about a payment that will fail", () => {
    expect(marksOf(onTrial({ next_payment_fails: true }), trialEntries)[1]).toEqual([
      "12-29",
      "Payment will fail",
      true,
    ]);
  });

  it("shows the reminders, but not the emails that come with another mark", () => {
    expect(marksOf(isReadOnly(), readOnlyEntries)).toEqual([
      ["12-22", "Trial started", false],
      ["12-26", "Trial ends soon", false],
      ["12-29", "Paid $10.00", false],
      ["01-29", "Not paid", false],
      ["02-01", "Reminder", false],
      ["02-05", "Read only", false],
    ]);
  });

  it("has one mark a day with the most important news", () => {
    const [pro, late] = [
      makeState(makeSubscription()),
      makeState(makeSubscription({ status: "past_due" })),
    ];
    const team = makeState(makeSubscription({ plan: "team", seats: 5 }));
    const entries = [
      makeEntry("customer.subscription.updated", late, team),
      makeEntry("invoice.payment_failed", pro, late),
      makeEntry("customer.subscription.updated", team, pro),
    ];
    const { marks } = daysOf(isLate({ now: TODAY }), entries);
    expect(marks).toMatchObject([{ label: "Not paid", more: 2, tone: "bad" }]);
  });

  it("shows how a failed payment turned out when that happened the same day", () => {
    const [pro, late] = [
      makeState(makeSubscription()),
      makeState(makeSubscription({ status: "past_due" }), { banner: "payment_failed" }),
    ];
    const cancelled = makeState(makeSubscription({ cancel_at: RENEWS }));
    const failed = makeEntry("invoice.payment_failed", pro, late);
    const arrived = makeEntry("invoice.paid", late, pro);
    const later = makeEntry("customer.subscription.updated", pro, cancelled);
    const paid = { label: "Paid late", tone: "good" };
    expect(daysOf(onPro(), [arrived, failed]).marks[0]).toMatchObject({ ...paid, more: 1 });
    expect(daysOf(onPro(), [later, arrived, failed]).marks[0]).toMatchObject({ ...paid, more: 2 });
    const tomorrow = onPro({ now: "2026-12-23T14:50:20Z" });
    expect(daysOf(tomorrow, [arrived, failed]).marks[0]).toMatchObject(paid);
  });

  it("hides a declined card when the change worked on the same day", () => {
    const pro = makeState(makeSubscription());
    const team = makeState(makeSubscription({ plan: "team", seats: 5 }));
    const declined = makeEntry("invoice.payment_failed", pro, pro);
    const changed = makeEntry("customer.subscription.updated", pro, team);
    const me = onPro({ plan: "team", seats: 5 });
    expect(daysOf(me, [declined]).marks[0]).toMatchObject({ label: "Card declined", tone: "bad" });
    expect(daysOf(me, [changed, declined]).marks[0]).toMatchObject({
      label: "Changed to Team",
      tone: "good",
    });
  });
});

describe("the days in words", () => {
  it("say from when to when", () => {
    const days = daysOf(isLate(), lateEntries);
    expect(days.stretches.map((stretch) => describeStretch(stretch, days))).toEqual([
      "Free, until 22 December",
      "Pro, free trial, from 22 December",
      "Pro, $10.00 a month, from 29 December",
      "Pro, payment late, from 29 January",
      "Read only, from 5 February, if nothing changes",
    ]);
    const free = daysOf(makeMe(), []);
    expect(free.stretches.map((stretch) => describeStretch(stretch, free))).toEqual(["Free"]);
  });

  it("say what is planned", () => {
    const days = daysOf(onTrial(), trialEntries);
    expect(describeDay(toDay(TODAY), days)).toBe("Tuesday, 22 December: Pro, free trial");
    expect(describeDay(toDay(RENEWS), days)).toBe(
      "Friday, 29 January: Pro, $10.00 a month, if nothing changes",
    );
  });
});
