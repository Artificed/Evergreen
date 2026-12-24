import { describe, expect, it } from "vitest";
import {
  formatAgo,
  formatCount,
  formatDay,
  formatList,
  formatLongDay,
  formatMoney,
  formatShare,
  formatShortDay,
  formatTime,
  formatTimeLeft,
} from "@/lib/format";

describe("dates", () => {
  const lateInTheDay = "2027-02-05T23:30:00Z";

  it("uses UTC, like the emails", () => {
    expect(formatDay(lateInTheDay)).toBe("5 February");
    expect(formatLongDay(lateInTheDay)).toBe("Friday, 5 February");
    expect(formatTime(lateInTheDay)).toBe("23:30");
  });

  it("has three letters for every month", () => {
    const days = Array.from({ length: 12 }, (_, month) =>
      formatShortDay(new Date(Date.UTC(2027, month, month + 1))),
    );
    expect(days.join(", ")).toBe(
      "1 Jan, 2 Feb, 3 Mar, 4 Apr, 5 May, 6 Jun, 7 Jul, 8 Aug, 9 Sep, 10 Oct, 11 Nov, 12 Dec",
    );
  });

  it.each([
    ["2026-12-22T12:01:00Z", "1 minute"],
    ["2026-12-22T12:45:00Z", "45 minutes"],
    ["2026-12-22T13:40:00Z", "2 hours"],
    ["2026-12-23T12:00:00Z", "24 hours"],
    ["2026-12-22T11:00:00Z", "0 minutes"],
  ])("says how long it is until %s", (until, text) => {
    expect(formatTimeLeft(until, "2026-12-22T12:00:00Z")).toBe(text);
  });

  it.each([
    ["2026-12-22T09:00:00Z", "3 hours ago"],
    ["2026-12-22T11:59:00Z", "1 minute ago"],
    ["2026-12-22T11:59:50Z", "Just now"],
  ])("says how long ago %s was", (moment, text) => {
    expect(formatAgo(moment, "2026-12-22T12:00:00Z")).toBe(text);
  });
});

describe("numbers", () => {
  it("has a comma for every thousand", () => {
    expect(formatCount(1_234_567)).toBe("1,234,567");
  });

  it.each([
    [5_230, 5_230, "100%"],
    [5_229, 5_230, "99.98%"],
    [99_999, 100_000, "99.99%"],
    [0, 3, "0%"],
  ])("never says that %i of %i is better than it is", (part, whole, text) => {
    expect(formatShare(part, whole)).toBe(text);
  });
});

describe("money", () => {
  it.each([
    [0, "$0.00"],
    [1000, "$10.00"],
    [-677, "-$6.77"],
    [123456, "$1,234.56"],
  ])("turns %i cents into %s", (cents, text) => {
    expect(formatMoney(cents)).toBe(text);
  });

  it("knows other currencies", () => {
    expect(formatMoney(1000, "eur")).toBe("€10.00");
  });
});

it("joins words like a sentence", () => {
  expect(formatList(["50 projects", "analytics", "export"])).toBe(
    "50 projects, analytics and export",
  );
});
