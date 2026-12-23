import type { TimelineEntry } from "@/api/queries";
import { describeEntry, type EntrySummary } from "@/timeline/describe-entry";

export type Happening = { entry: TimelineEntry; summary: EntrySummary | null; at: number };

export function inOrder(entries: readonly TimelineEntry[]): Happening[] {
  return entries
    .map((entry) => {
      const summary = describeEntry(entry);
      return { entry, summary, at: Date.parse(summary?.at ?? entry.at) };
    })
    .sort((one, other) => other.at - one.at || other.entry.version - one.entry.version);
}
