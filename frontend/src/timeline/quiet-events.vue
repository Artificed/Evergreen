<script setup lang="ts">
import { computed } from "vue";
import type { TimelineEntry } from "@/api/queries";
import { formatTime } from "@/lib/format";
import { describeArrival } from "@/timeline/describe-arrival";
import EntryDate from "@/timeline/entry-date.vue";
import EventName from "@/timeline/event-name.vue";

const { day, entries } = defineProps<{
  day: number | null;
  entries: readonly TimelineEntry[];
}>();

const time = computed(() => {
  const [first, ...others] = new Set(entries.map(({ at }) => formatTime(at)));
  return first && others.length === 0 ? first : null;
});

const count = computed(() => {
  const more = day === null ? "more " : "";
  return entries.length > 1 ? `${entries.length} ${more}events` : `One ${more}event`;
});
</script>

<template>
  <div
    :class="day === null ? 'border-rule' : 'border-ink'"
    class="border-t pt-4 pb-5 lg:grid lg:ledger-columns"
  >
    <EntryDate :day="day" :time="time" />
    <details class="lg:col-span-2 lg:col-start-2">
      <summary class="w-fit cursor-pointer text-small text-soft hover:text-ink">
        {{ count }} arrived and changed nothing
      </summary>
      <ul class="mt-2 text-small wrap-anywhere">
        <li v-for="entry in entries" :key="entry.version">
          <EventName :name="entry.event.type" />
          at {{ formatTime(entry.at) }}{{ describeArrival(entry) }}
        </li>
      </ul>
    </details>
  </div>
</template>
