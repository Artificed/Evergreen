<script setup lang="ts">
import { computed } from "vue";
import { formatTime } from "@/lib/format";
import { describeArrival } from "@/timeline/describe-arrival";
import { isOwnStep } from "@/timeline/describe-entry";
import { emailAnchor } from "@/timeline/email-anchor";
import EntryDate from "@/timeline/entry-date.vue";
import EventName from "@/timeline/event-name.vue";
import type { Change } from "@/timeline/group-by-day";

const { day, entry, hasInbox, summary } = defineProps<
  Change & { day: number | null; hasInbox: boolean }
>();

const isOwn = computed(() => isOwnStep(entry));
const anchor = computed(() => (summary.hasEmail && hasInbox ? emailAnchor(entry.id) : null));

const changes = computed(() =>
  summary.changes.length > 0 || isOwn.value ? summary.changes : ["Nothing"],
);

function unfold(id: string) {
  document.getElementById(id)?.closest("details")?.setAttribute("open", "");
}
</script>

<template>
  <article
    :class="day === null ? 'border-rule' : 'border-ink'"
    class="border-t pt-4 pb-5 lg:grid lg:ledger-columns"
  >
    <EntryDate :day="day" :time="formatTime(summary.at)" />
    <div class="flex flex-wrap items-baseline gap-x-5 lg:col-span-3">
      <h4 :class="{ 'text-alarm': summary.tone === 'bad' }" class="text-entry">
        {{ summary.title }}
      </h4>
      <a v-if="anchor" :href="`#${anchor}`" class="text-small" @click="unfold(anchor)">
        Read the email
      </a>
    </div>
    <dl
      v-if="summary.decision"
      class="mt-2 grid gap-y-2 text-small lg:col-span-3 lg:col-start-2 lg:mt-1.5 lg:grid-cols-subgrid"
    >
      <div>
        <dt :class="isOwn ? 'lg:inline' : 'lg:sr-only'" class="text-soft">
          {{ isOwn ? "Evergreen ran" : "Stripe sent" }}
        </dt>
        {{ " " }}
        <dd :class="{ 'lg:inline': isOwn }" class="wrap-anywhere">
          <EventName :name="entry.event.type" />{{ describeArrival(entry) }}
        </dd>
      </div>
      <div>
        <dt class="text-soft lg:sr-only">Evergreen decided</dt>
        <dd>{{ summary.decision }}</dd>
      </div>
      <div v-if="changes.length > 0">
        <dt class="text-soft lg:sr-only">Changed</dt>
        <dd v-for="change in changes" :key="change">{{ change }}</dd>
      </div>
    </dl>
  </article>
</template>
