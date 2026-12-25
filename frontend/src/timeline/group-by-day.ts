import type { TimelineEntry } from "@/api/queries";
import { toDay } from "@/chart/days";
import type { EntrySummary } from "@/timeline/describe-entry";
import type { DescribedEntry } from "@/timeline/entries";

export type Change = { entry: TimelineEntry; summary: EntrySummary };
export type DayGroup = { day: number; changes: Change[]; quiet: TimelineEntry[] };

export function groupByDay(entries: readonly DescribedEntry[]): DayGroup[] {
  const groups = new Map<number, DayGroup>();
  for (const { at, entry, summary } of entries) {
    const day = toDay(at);
    const group = groups.get(day) ?? { day, changes: [], quiet: [] };
    groups.set(day, group);
    if (summary) {
      group.changes.push({ entry, summary });
    } else {
      group.quiet.push(entry);
    }
  }
  return [...groups.values()];
}
