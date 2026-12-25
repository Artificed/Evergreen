import type { TimelineEntry } from "@/api/queries";
import { describeEntry, type EntrySummary } from "@/timeline/describe-entry";

export type DescribedEntry = { entry: TimelineEntry; summary: EntrySummary | null; at: number };

export function describeEntries(entries: readonly TimelineEntry[]): DescribedEntry[] {
  return entries
    .map((entry) => {
      const summary = describeEntry(entry);
      return { entry, summary, at: Date.parse(summary?.at ?? entry.at) };
    })
    .sort((one, other) => other.at - one.at || other.entry.version - one.entry.version);
}

export const describeArrival = ({ again, tries }: TimelineEntry) =>
  `${again ? ", again" : ""}${tries > 1 ? `, after ${tries} tries` : ""}`;

export const emailAnchor = (id: string) => `email-${id}`;
