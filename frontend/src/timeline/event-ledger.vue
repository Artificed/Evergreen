<script setup lang="ts">
import { computed } from "vue";
import type { DescribedEntry } from "@/timeline/entries";
import { groupByDay } from "@/timeline/group-by-day";
import LedgerEntry from "@/timeline/ledger-entry.vue";
import QuietEvents from "@/timeline/quiet-events.vue";

const { entries } = defineProps<{ entries: readonly DescribedEntry[]; hasInbox?: boolean }>();

const days = computed(() => groupByDay(entries));
</script>

<template>
  <div>
    <div aria-hidden="true" class="hidden pb-2 text-small text-soft lg:grid lg:ledger-columns">
      <span class="col-start-2">Stripe sent</span>
      <span>Changes</span>
    </div>
    <ol>
      <li v-for="{ changes, day, quiet } in days" :id="`day-${day}`" :key="day">
        <LedgerEntry
          v-for="({ entry, summary }, index) in changes"
          :key="entry.version"
          :day="index === 0 ? day : null"
          :entry="entry"
          :has-inbox="hasInbox"
          :summary="summary"
        />
        <QuietEvents
          v-if="quiet.length > 0"
          :day="changes.length === 0 ? day : null"
          :entries="quiet"
        />
      </li>
    </ol>
  </div>
</template>
