import type { Summary } from "@/account/account-state";
import type { Alarm, Comparison, Objective, SiteHealth } from "@/health/queries";
import {
  formatAgo,
  formatCount,
  formatDay,
  formatList,
  formatShare,
  formatTime,
} from "@/lib/format";

const TOO_OLD = 3_600_000;
const MOST_NAMED_DAYS = 3;

const dayAndTime = (moment: string) => `${formatDay(moment)} at ${formatTime(moment)}`;

const isUsedUp = ({ budget_used }: Objective) => budget_used !== null && budget_used > 1;

export const withState = (alarms: readonly Alarm[], state: Alarm["state"]) =>
  alarms.filter((alarm) => alarm.state === state);

export function describeHealth(health: SiteHealth, now: number): Summary {
  const { alarms, checked_at, objectives } = health;
  if (checked_at === null) {
    return {
      tone: "quiet",
      title: "Nothing is measured yet",
      text: "The live site and the test site check themselves every 15 minutes. A preview of a change is never measured.",
    };
  }
  if (now - Date.parse(checked_at) > TOO_OLD) {
    return {
      tone: "bad",
      title: "The last check is too old",
      text: `These numbers are from ${dayAndTime(checked_at)}, but there should be new ones every 15 minutes.`,
    };
  }
  const on = withState(alarms, "alarm").length;
  if (on > 0) {
    return {
      tone: "bad",
      title: on === 1 ? "1 warning is on" : `${on} warnings are on`,
      text: "The runbook of a warning explains what to do.",
    };
  }
  const broken = objectives.filter(isUsedUp).length;
  if (broken > 0) {
    return {
      tone: "bad",
      title: broken === 1 ? "1 promise wasn't kept" : `${broken} promises weren't kept`,
      text: "More went wrong in the last 30 days than the promise allows.",
    };
  }
  const silent = withState(alarms, "no_data").length;
  if (silent > 0) {
    return {
      tone: "quiet",
      title: silent === 1 ? "1 warning has no data" : `${silent} warnings have no data`,
      text: "Either it's new, or something that should run doesn't.",
    };
  }
  return {
    tone: "good",
    title: "Everything works",
    text: `The site checks itself every 15 minutes, and the last time was ${formatAgo(checked_at, now).toLowerCase()}.`,
  };
}

export function describeObjective(objective: Objective): Omit<Summary, "title"> {
  const { budget_used, good, total } = objective;
  if (budget_used === null) {
    return { tone: "quiet", text: "Nothing was measured in the last 30 days." };
  }
  const share = `In the last 30 days it was ${formatShare(good, total)} of ${formatCount(total)}`;
  if (isUsedUp(objective)) {
    return { tone: "bad", text: `${share}, so the error budget is used up.` };
  }
  const left = budget_used === 0 ? "the whole" : `${Math.floor((1 - budget_used) * 100)}% of the`;
  return { tone: "good", text: `${share}, and ${left} error budget is left.` };
}

export type Bar = { day: string; good: number; total: number; state: "empty" | "kept" | "missed" };

const DAY = 86_400_000;
const SHOWN_DAYS = 30;

const stateOf = (good: number, total: number, goal: number): Bar["state"] => {
  if (total === 0) {
    return "empty";
  }
  return good / total >= goal ? "kept" : "missed";
};

export function layOutBars({ days, goal }: Objective, until: string): Bar[] {
  const known = new Map(days.map((day) => [day.day, day]));
  return Array.from({ length: SHOWN_DAYS }, (_, index) => {
    const moment = Date.parse(until) - (SHOWN_DAYS - 1 - index) * DAY;
    const day = new Date(moment).toISOString().slice(0, 10);
    const { good, total } = known.get(day) ?? { good: 0, total: 0 };
    return { day, good, total, state: stateOf(good, total, goal) };
  });
}

export function describeBar({ day, good, total }: Bar): string {
  const numbers =
    total === 0 ? "nothing measured" : `${formatCount(good)} of ${formatCount(total)}`;
  return `${formatDay(day)}: ${numbers}`;
}

export function describeBars(bars: readonly Bar[]): string {
  const count = (state: Bar["state"]) => bars.filter((bar) => bar.state === state).length;
  return `Of the last 30 days, ${count("kept")} kept the promise, ${count("missed")} didn't and ${count("empty")} had nothing to measure`;
}

export function describeMissed(bars: readonly Bar[]): string | null {
  const missed = bars.filter(({ state }) => state === "missed").map(({ day }) => formatDay(day));
  if (missed.length === 0) {
    return null;
  }
  const when = missed.length > MOST_NAMED_DAYS ? `${missed.length} days` : formatList(missed);
  return `The promise wasn't kept on ${when}.`;
}

export function describeAlarm({ since, state }: Alarm): string {
  return `${state === "alarm" ? "On" : "Without data"} since ${dayAndTime(since)}`;
}

export function describeQuiet(alarms: readonly Alarm[]): string {
  const quiet = withState(alarms, "ok").length;
  if (quiet === alarms.length) {
    return `None of the ${quiet} warnings is on.`;
  }
  return quiet === 1 ? "The other one is quiet." : `The other ${quiet} are quiet.`;
}

const CORRECTED = ["nothing was different", "1 was different and has been corrected"];

export function describeComparison(comparison: Comparison): string {
  const { compared, corrected, failed, started_at } = comparison;
  const accounts = compared === 1 ? "1 account was" : `${formatCount(compared)} accounts were`;
  const found = CORRECTED[corrected] ?? `${corrected} were different and have been corrected`;
  const missing = failed > 0 ? ` ${failed} couldn't be compared.` : "";
  return `${accounts} compared on ${dayAndTime(started_at)}, and ${found}.${missing}`;
}
