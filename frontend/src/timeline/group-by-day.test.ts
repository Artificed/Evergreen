import { describe, expect, it } from "vitest";
import { toDay } from "@/chart/days";
import { FREE_STATE, makeEntry, makeState, makeSubscription } from "@/testing/fixtures";
import { readOnlyEntries, trialEntries } from "@/testing/scenarios";
import { describeEntries } from "@/timeline/entries";
import { groupByDay } from "@/timeline/group-by-day";

const summarize = (entries: Parameters<typeof describeEntries>[0]) =>
  groupByDay(describeEntries(entries)).map(({ day, changes, quiet }) => ({
    day,
    titles: changes.map(({ summary }) => summary.title),
    quiet: quiet.length,
  }));

describe("the list of days", () => {
  it("puts everything on the day it happened, also when it was noticed later", () => {
    expect(summarize(readOnlyEntries)).toEqual([
      {
        day: toDay("2027-02-05"),
        titles: ["Evergreen sent the last email about the payment", "The account became read only"],
        quiet: 0,
      },
      { day: toDay("2027-02-01"), titles: ["Evergreen sent a reminder"], quiet: 0 },
      {
        day: toDay("2027-01-29"),
        titles: [
          "Evergreen sent an email about the failed payment",
          "The payment of $10.00 failed",
        ],
        quiet: 2,
      },
      {
        day: toDay("2026-12-29"),
        titles: ["Evergreen sent a receipt", "The trial ended and $10.00 was paid"],
        quiet: 2,
      },
      {
        day: toDay("2026-12-26"),
        titles: ["Evergreen sent an email about the end of the trial"],
        quiet: 0,
      },
      { day: toDay("2026-12-22"), titles: ["The Pro trial started"], quiet: 5 },
    ]);
  });

  it("keeps a day on which nothing changed", () => {
    const pro = makeState(makeSubscription());
    const quiet = makeEntry("test_helpers.test_clock.ready", pro, pro, {
      at: "2026-12-23T13:50:20Z",
    });
    const started = makeEntry("customer.subscription.created", FREE_STATE, pro);
    expect(summarize([quiet, started])).toEqual([
      { day: toDay("2026-12-23"), titles: [], quiet: 1 },
      { day: toDay("2026-12-22"), titles: ["Pro started"], quiet: 0 },
    ]);
  });

  it("is empty before the first event", () => {
    expect(summarize([])).toEqual([]);
    expect(summarize(trialEntries)).toHaveLength(1);
  });
});
