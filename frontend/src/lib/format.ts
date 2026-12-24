const UTC = { timeZone: "UTC" } as const;
const weekday = new Intl.DateTimeFormat("en-GB", { ...UTC, weekday: "long" });
const dayAndMonth = new Intl.DateTimeFormat("en-GB", { ...UTC, day: "numeric", month: "long" });
const shortMonth = new Intl.DateTimeFormat("en-GB", { ...UTC, month: "short" });
const clock = new Intl.DateTimeFormat("en-GB", { ...UTC, hour: "2-digit", minute: "2-digit" });
const list = new Intl.ListFormat("en-GB");
const count = new Intl.NumberFormat("en-US");

export type Moment = Date | number | string;

const toDate = (moment: Moment) => new Date(moment);

export const formatDay = (moment: Moment) => dayAndMonth.format(toDate(moment));

export const formatLongDay = (moment: Moment) =>
  `${weekday.format(toDate(moment))}, ${formatDay(moment)}`;

export const formatShortDay = (moment: Moment) =>
  `${toDate(moment).getUTCDate()} ${shortMonth.format(toDate(moment)).slice(0, 3)}`;

export const formatTime = (moment: Moment) => clock.format(toDate(moment));

export const formatList = (words: readonly string[]) => list.format(words);

export const formatCount = (amount: number) => count.format(amount);

export const formatShare = (part: number, whole: number) =>
  `${Math.floor((part * 10_000) / whole) / 100}%`;

export function formatMoney(cents: number, currency = "usd"): string {
  return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(cents / 100);
}

export function formatAgo(moment: Moment, now: Moment): string {
  const time = formatTimeLeft(now, moment);
  return time.startsWith("0 ") ? "Just now" : `${time} ago`;
}

export function formatTimeLeft(until: Moment, now: Moment): string {
  const minutes = Math.max(0, Math.round((+toDate(until) - +toDate(now)) / 60_000));
  const [count, unit] = minutes >= 90 ? [Math.round(minutes / 60), "hour"] : [minutes, "minute"];
  return `${count} ${unit}${count === 1 ? "" : "s"}`;
}
