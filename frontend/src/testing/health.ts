import type { Alarm, Comparison, Objective, SiteHealth } from "@/health/queries";

const MINUTE = 60_000;
const DAY = 1_440 * MINUTE;

export const minutesAgo = (minutes: number) =>
  new Date(Date.now() - minutes * MINUTE).toISOString();

export const dayBefore = (days: number) =>
  new Date(Date.now() - days * DAY).toISOString().slice(0, 10);

export const UNMEASURED: SiteHealth = {
  checked_at: null,
  objectives: [],
  alarms: [],
  comparison: null,
};

export const makeObjective = (changes: Partial<Objective> = {}): Objective => ({
  name: "webhooks",
  promise: "99.9% of the valid webhooks get a 200",
  goal: 0.999,
  good: 5_228,
  total: 5_230,
  budget_used: 2 / 5.23,
  days: [
    { day: dayBefore(2), good: 1_229, total: 1_230 },
    { day: dayBefore(1), good: 503, total: 504 },
    { day: dayBefore(0), good: 3_496, total: 3_496 },
  ],
  ...changes,
});

export const makeAlarm = (name: string, changes: Partial<Alarm> = {}): Alarm => ({
  name,
  state: "ok",
  since: minutesAgo(3_000),
  text: "Something is wrong.",
  runbook: `https://github.com/Artificed/Evergreen/blob/main/docs/runbooks/${name}.md`,
  ...changes,
});

export const makeComparison = (changes: Partial<Comparison> = {}): Comparison => ({
  started_at: "2026-12-24T03:47:00Z",
  finished_at: "2026-12-24T03:50:12Z",
  compared: 12,
  corrected: 0,
  failed: 0,
  accounts: [],
  ...changes,
});

export const makeHealth = (changes: Partial<SiteHealth> = {}): SiteHealth => ({
  checked_at: minutesAgo(5),
  objectives: [
    makeObjective(),
    makeObjective({
      name: "changes",
      promise: "99.5% of the events change the access of their customer within 60 seconds",
      goal: 0.995,
      good: 830,
      total: 830,
      budget_used: 0,
      days: [{ day: dayBefore(0), good: 830, total: 830 }],
    }),
    makeObjective({
      name: "access",
      promise: "99% of the access checks answer in less than 200 milliseconds",
      goal: 0.99,
      good: 0,
      total: 0,
      budget_used: null,
      days: [],
    }),
  ],
  alarms: [makeAlarm("canary"), makeAlarm("failures"), makeAlarm("reconciler")],
  comparison: makeComparison(),
  ...changes,
});

export const TROUBLED = makeHealth({
  alarms: [
    makeAlarm("canary", {
      state: "alarm",
      since: "2026-12-24T03:15:00Z",
      text: "The canary uses the site like a visitor every 15 minutes. It failed three times in a row, or it didn't run.",
    }),
    makeAlarm("failures"),
    makeAlarm("reconciler", { state: "no_data", since: "2026-12-24T04:00:00Z" }),
  ],
  comparison: makeComparison({
    corrected: 2,
    failed: 1,
    accounts: [
      { customer_id: "cus-1", fields: ["access.plan", "subscription.seats"] },
      { customer_id: "7c21aa90-other", fields: ["invoice in_1UpXbKFFNWjs9DojH2mPq9Zd"] },
      { customer_id: "b3f8e1d4-other", fields: [] },
    ],
  }),
});
