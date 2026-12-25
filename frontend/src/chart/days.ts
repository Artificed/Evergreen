import type { Tone } from "@/account/account-state";
import type { Schema } from "@/api/client";
import type { Me, TimelineEntry } from "@/api/queries";
import { formatDay, formatLongDay, formatMoney, type Moment } from "@/lib/format";
import { monthlyPrice, type PlanName, planOf } from "@/plans/plans";
import { isOwnStep } from "@/timeline/describe-entry";
import type { Happening } from "@/timeline/happenings";

const DAY_MS = 86_400_000;
const DEMO_MS = DAY_MS;
const DAYS_BEFORE = 45;
const DAYS_AFTER = 80;
const GRACE_MS = 7 * DAY_MS;

export type Level = PlanName | "read_only";
export type Access = { level: Level; note: string | null; late: boolean };
export type Stretch = Access & { from: number; days: number };
export type Mark = { day: number; tone: Tone; label: string; more: number; planned: boolean };
export type Days = {
  first: number;
  last: number;
  today: number;
  stretches: Stretch[];
  marks: Mark[];
};

const FREE: Access = { level: "free", note: null, late: false };
const READ_ONLY: Access = { level: "read_only", note: "Read only", late: true };
const TONES: readonly Tone[] = ["bad", "good", "quiet"];

export const toDay = (moment: Moment) => Math.floor(+new Date(moment) / DAY_MS);

export const toDate = (day: number) => new Date(day * DAY_MS);

const endOf = (day: number) => (day + 1) * DAY_MS - 1;

const isPast = (moment: string | null, now: number) => moment !== null && now >= Date.parse(moment);

type Terms = { seats: number | null; trial: boolean; late: boolean };

function accessTo(level: PlanName, { late, seats, trial }: Terms): Access {
  if (late) {
    return { level, note: "Payment late", late };
  }
  const price = formatMoney(monthlyPrice(planOf(level), seats));
  return { level, note: trial ? "Free trial" : `${price} a month`, late };
}

function accessAfter({ subscription, access }: Schema<"CustomerState">, now: number): Access {
  const over = isPast(access.valid_until, now);
  const late = access.banner === "payment_failed";
  if (access.plan === "free" || (over && isPast(subscription?.cancel_at ?? null, now))) {
    return FREE;
  }
  if (access.read_only || (over && late)) {
    return READ_ONLY;
  }
  return accessTo(access.plan, {
    late,
    seats: subscription?.seats ?? null,
    trial: subscription?.status === "trialing",
  });
}

function daysOfAFailedPayment({ next_payment_at, next_payment_fails, read_only_at }: Me) {
  if (read_only_at) {
    return { late: 0, readOnly: Date.parse(read_only_at) };
  }
  const late = next_payment_fails && next_payment_at ? Date.parse(next_payment_at) : Infinity;
  return { late, readOnly: late + GRACE_MS };
}

function accessFrom(me: Me, now: number): Access {
  const { late, readOnly } = daysOfAFailedPayment(me);
  if (me.plan === "free" || isPast(me.ends_at, now)) {
    return FREE;
  }
  if (me.read_only || now >= readOnly) {
    return READ_ONLY;
  }
  return accessTo(me.plan, {
    late: now >= late,
    seats: me.seats,
    trial: me.trial_ends_at !== null && !isPast(me.trial_ends_at, now),
  });
}

const isSame = (one: Access, other: Access) =>
  one.level === other.level && one.note === other.note && one.late === other.late;

function layStretches(me: Me, happenings: readonly Happening[], first: number, last: number) {
  const today = toDay(me.now);
  const stretches: Stretch[] = [];
  const waiting = happenings.filter(({ entry }) => !isOwnStep(entry));
  let latest: TimelineEntry | null = null;
  for (let day = first; day <= last; day += 1) {
    for (let next = waiting.at(-1); next && toDay(next.at) <= day; next = waiting.at(-1)) {
      latest = latest && latest.version > next.entry.version ? latest : next.entry;
      waiting.pop();
    }
    const past = latest ? accessAfter(latest.after, endOf(day)) : FREE;
    const access =
      day < today ? past : accessFrom(me, day === today ? +new Date(me.now) : endOf(day));
    const current = stretches.at(-1);
    if (current && isSame(current, access)) {
      current.days += 1;
    } else {
      stretches.push({ from: day, days: 1, ...access });
    }
  }
  return stretches;
}

function placeMarks(
  me: Me,
  happenings: readonly Happening[],
  stretches: readonly Stretch[],
): Mark[] {
  const marks = new Map<number, Mark>();
  for (const { at, summary } of happenings) {
    if (summary?.label) {
      const { tone, label } = summary;
      const day = toDay(at);
      const known = marks.get(day);
      const solved = known?.tone === "good" && !stretchOn(day, stretches)?.late;
      const louder = !known || (!solved && TONES.indexOf(tone) < TONES.indexOf(known.tone));
      const more = known ? known.more + 1 : 0;
      marks.set(day, { ...(louder ? { day, tone, label, planned: false } : known), more });
    }
  }
  if (me.next_payment_at) {
    const day = toDay(me.next_payment_at);
    const next: Pick<Mark, "label" | "tone"> = me.next_payment_fails
      ? { label: "Payment will fail", tone: "bad" }
      : { label: "Next payment", tone: "good" };
    const known = marks.get(day);
    marks.set(day, { ...next, day, more: known ? known.more + 1 : 0, planned: true });
  }
  return [...marks.values()].sort((one, other) => one.day - other.day);
}

export function layOutDays(me: Me, happenings: readonly Happening[]): Days {
  const today = toDay(me.now);
  const created = me.expires_at ? +new Date(me.expires_at) - DEMO_MS : +new Date(me.now);
  const start = Math.min(today, toDay(created), toDay(happenings.at(-1)?.at ?? me.now));
  const first = start - DAYS_BEFORE;
  const last = today + DAYS_AFTER;
  const stretches = layStretches(me, happenings, first, last);
  return { first, last, today, stretches, marks: placeMarks(me, happenings, stretches) };
}

export const nameOf = (level: Level) => (level === "read_only" ? "Read only" : planOf(level).name);

function describeLevel({ level, note }: Access, ...more: string[]): string {
  const extra = note && level !== "read_only" ? [note.charAt(0).toLowerCase() + note.slice(1)] : [];
  return [nameOf(level), ...extra, ...more].join(", ");
}

const unless = (day: number, today: number) => (day > today ? ["if nothing changes"] : []);

export function describeStretch(stretch: Stretch, { first, last, today }: Days): string {
  const { from, days } = stretch;
  if (from > first) {
    return describeLevel(stretch, `from ${formatDay(toDate(from))}`, ...unless(from, today));
  }
  const end = from + days;
  return end > last
    ? describeLevel(stretch)
    : describeLevel(stretch, `until ${formatDay(toDate(end))}`);
}

export const stretchOn = (day: number, stretches: readonly Stretch[]) =>
  stretches.findLast(({ from }) => from <= day) ?? stretches[0];

export function describeDay(day: number, { stretches, today }: Days): string {
  const stretch = stretchOn(day, stretches);
  const date = formatLongDay(toDate(day));
  return stretch ? `${date}: ${describeLevel(stretch, ...unless(day, today))}` : date;
}
