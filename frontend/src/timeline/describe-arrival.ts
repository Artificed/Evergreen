import type { TimelineEntry } from "@/api/queries";

export const describeArrival = ({ again, tries }: TimelineEntry) =>
  `${again ? ", again" : ""}${tries > 1 ? `, after ${tries} tries` : ""}`;
