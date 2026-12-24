import { describe, expect, it } from "vitest";
import {
  describeBar,
  describeBars,
  describeComparison,
  describeHealth,
  describeMissed,
  describeObjective,
  describeQuiet,
  layOutBars,
} from "@/health/describe-health";
import { makeAlarm, makeComparison, makeHealth, makeObjective } from "@/testing/health";

const NOW = Date.parse("2026-12-24T10:20:00Z");
const CHECKED = "2026-12-24T10:15:00Z";

const healthy = (changes = {}) => makeHealth({ checked_at: CHECKED, ...changes });
const on = (name: string) => makeAlarm(name, { state: "alarm" });
const silent = (name: string) => makeAlarm(name, { state: "no_data" });
const broken = makeObjective({ good: 990, total: 1_000, budget_used: 10 });

describe("the health of the site", () => {
  it("is good when nothing is wrong", () => {
    expect(describeHealth(healthy(), NOW)).toEqual({
      tone: "good",
      title: "Everything works",
      text: "The site checks itself every 15 minutes, and the last time was 5 minutes ago.",
    });
  });

  it.each([
    ["1 warning is on", { alarms: [on("canary"), silent("failures")] }],
    ["2 warnings are on", { alarms: [on("canary"), on("failures")], objectives: [broken] }],
    ["1 promise wasn't kept", { objectives: [broken, makeObjective()] }],
    ["2 promises weren't kept", { objectives: [broken, broken], alarms: [silent("canary")] }],
    ["The last check is too old", { checked_at: "2026-12-24T09:15:00Z", alarms: [on("canary")] }],
  ])("is bad when it says: %s", (title, changes) => {
    expect(describeHealth(healthy(changes), NOW)).toMatchObject({ tone: "bad", title });
  });

  it.each([
    ["1 warning has no data", { alarms: [silent("canary"), makeAlarm("failures")] }],
    ["2 warnings have no data", { alarms: [silent("canary"), silent("failures")] }],
    ["Nothing is measured yet", { checked_at: null }],
  ])("is unknown when it says: %s", (title, changes) => {
    expect(describeHealth(healthy(changes), NOW)).toMatchObject({ tone: "quiet", title });
  });

  it("says from when old numbers are", () => {
    expect(describeHealth(healthy({ checked_at: "2026-12-23T22:00:00Z" }), NOW).text).toBe(
      "These numbers are from 23 December at 22:00, but there should be new ones every 15 minutes.",
    );
  });
});

describe("a promise", () => {
  it.each([
    [
      { good: 5_229, total: 5_230, budget_used: 0.2 },
      "good",
      "99.98% of 5,230, and 80% of the error budget is left.",
    ],
    [
      { good: 800, total: 800, budget_used: 0 },
      "good",
      "100% of 800, and the whole error budget is left.",
    ],
    [
      { good: 999, total: 1_000, budget_used: 1 },
      "good",
      "99.9% of 1,000, and 0% of the error budget is left.",
    ],
    [
      { good: 99_999, total: 100_000, budget_used: 0.01 },
      "good",
      "99.99% of 100,000, and 99% of the error budget is left.",
    ],
    [
      { good: 990, total: 1_000, budget_used: 10 },
      "bad",
      "99% of 1,000, so the error budget is used up.",
    ],
  ])("with %o is %s", (numbers, tone, text) => {
    expect(describeObjective(makeObjective(numbers))).toEqual({
      tone,
      text: `In the last 30 days it was ${text}`,
    });
  });

  it("can have nothing to measure", () => {
    expect(describeObjective(makeObjective({ good: 0, total: 0, budget_used: null }))).toEqual({
      tone: "quiet",
      text: "Nothing was measured in the last 30 days.",
    });
  });
});

describe("the bars of a promise", () => {
  const objective = makeObjective({
    days: [
      { day: "2026-11-25", good: 999, total: 1_000 },
      { day: "2026-12-22", good: 1_003, total: 1_005 },
      { day: "2026-12-24", good: 7, total: 7 },
    ],
  });
  const bars = layOutBars(objective, CHECKED);

  it("are the last 30 days, with today as the last one", () => {
    expect(bars).toHaveLength(30);
    expect(bars[0]).toEqual({ day: "2026-11-25", good: 999, total: 1_000, state: "kept" });
    expect(bars[1]).toEqual({ day: "2026-11-26", good: 0, total: 0, state: "empty" });
    expect(bars.at(-3)).toMatchObject({ day: "2026-12-22", state: "missed" });
    expect(bars.at(-1)).toMatchObject({ day: "2026-12-24", state: "kept" });
  });

  it("can be read without seeing them", () => {
    expect(describeBars(bars)).toBe(
      "Of the last 30 days, 2 kept the promise, 1 didn't and 27 had nothing to measure",
    );
    expect(describeBar(layOutBars(objective, CHECKED).at(-3) ?? never())).toBe(
      "22 December: 1,003 of 1,005",
    );
    expect(describeBar(bars[1] ?? never())).toBe("26 November: nothing measured");
  });

  it("name the days that missed the goal until there are too many", () => {
    const missed = (...days: number[]) =>
      describeMissed(
        layOutBars(
          { ...objective, days: days.map((day) => ({ day: `2026-12-${day}`, good: 0, total: 1 })) },
          CHECKED,
        ),
      );
    expect(missed()).toBeNull();
    expect(missed(22)).toBe("The promise wasn't kept on 22 December.");
    expect(missed(20, 21, 22)).toBe(
      "The promise wasn't kept on 20 December, 21 December and 22 December.",
    );
    expect(missed(19, 20, 21, 22)).toBe("The promise wasn't kept on 4 days.");
  });
});

describe("the quiet warnings", () => {
  it.each([
    [[makeAlarm("canary"), makeAlarm("failures")], "None of the 2 warnings is on."],
    [[on("canary"), makeAlarm("failures"), makeAlarm("rollout")], "The other 2 are quiet."],
    [[silent("canary"), makeAlarm("failures")], "The other one is quiet."],
  ])("are counted", (alarms, text) => {
    expect(describeQuiet(alarms)).toBe(text);
  });
});

describe("the comparison with Stripe", () => {
  it.each([
    [{}, "12 accounts were compared on 24 December at 03:47, and nothing was different."],
    [
      { compared: 1, corrected: 1 },
      "1 account was compared on 24 December at 03:47, and 1 was different and has been corrected.",
    ],
    [
      { corrected: 2, failed: 1 },
      "12 accounts were compared on 24 December at 03:47, and 2 were different and have been corrected. 1 couldn't be compared.",
    ],
  ])("says what it found", (changes, text) => {
    expect(describeComparison(makeComparison(changes))).toBe(text);
  });
});

function never(): never {
  throw new Error("This bar has to be there.");
}
