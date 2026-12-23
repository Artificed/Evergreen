import type { Tone } from "@/account/account-state";
import { type Days, type Level, type Mark, type Stretch, toDay } from "@/chart/days";
import { formatMoney } from "@/lib/format";
import { monthlyPrice, planOf } from "@/plans/plans";

const day = (date: string) => toDay(`2027-${date}T12:00:00Z`);

const PRICE = formatMoney(monthlyPrice(planOf("pro"), 1));
const MONTHLY = `${PRICE} a month`;
const LAST = day("05-09");

const STEPS: readonly [date: string, level: Level, note: string | null, late: boolean][] = [
  ["02-22", "free", null, false],
  ["03-01", "pro", "Free trial", false],
  ["03-08", "pro", MONTHLY, false],
  ["04-08", "pro", "Payment late", true],
  ["04-15", "read_only", "Read only", true],
  ["04-18", "pro", MONTHLY, false],
];

const MARKS: readonly [date: string, label: string, tone: Tone][] = [
  ["03-01", "Trial started", "good"],
  ["03-08", `Paid ${PRICE}`, "good"],
  ["04-08", "Payment failed", "bad"],
  ["04-18", "Card fixed", "good"],
];

const stretches = STEPS.map(([date, level, note, late], index): Stretch => {
  const from = day(date);
  const next = STEPS[index + 1];
  return { from, days: (next ? day(next[0]) : LAST + 1) - from, level, note, late };
});

const marks = MARKS.map(
  ([date, label, tone]): Mark => ({ day: day(date), label, tone, more: 0, planned: false }),
);

export const EXAMPLE_BEGINS = day("02-28");

export const EXAMPLE: Days = {
  first: day("02-22"),
  last: LAST,
  today: day("04-29"),
  stretches,
  marks,
};
