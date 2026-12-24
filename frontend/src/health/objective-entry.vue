<script setup lang="ts">
import { computed } from "vue";
import DayBars from "@/health/day-bars.vue";
import { describeMissed, describeObjective, layOutBars } from "@/health/describe-health";
import type { Objective } from "@/health/queries";
import { formatCount, formatDay } from "@/lib/format";

const { objective, until } = defineProps<{ objective: Objective; until: string }>();

const bars = computed(() => layOutBars(objective, until));
const missed = computed(() => describeMissed(bars.value));
const result = computed(() => describeObjective(objective));
</script>

<template>
  <h3 class="text-entry">{{ objective.promise }}</h3>
  <p class="mt-1" :class="{ 'text-alarm': result.tone === 'bad' }">{{ result.text }}</p>
  <template v-if="objective.total > 0">
    <DayBars :bars="bars" class="mt-4" />
    <p v-if="missed" class="mt-2">{{ missed }}</p>
    <details class="mt-2">
      <summary class="w-fit cursor-pointer text-small text-soft hover:text-ink">
        Every day in numbers
      </summary>
      <table class="numbers mt-2 w-full max-w-md border-b border-rule text-small">
        <caption class="sr-only">
          {{ objective.promise }}
        </caption>
        <thead class="text-left text-soft">
          <tr class="*:py-1.5 *:font-normal *:not-first:text-right">
            <th scope="col">Day</th>
            <th scope="col">Went well</th>
            <th scope="col">All</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="{ day, good, total } in objective.days.toReversed()"
            :key="day"
            class="border-t border-rule *:py-1.5 *:not-first:text-right first:border-ink"
          >
            <th class="text-left font-normal" scope="row">{{ formatDay(day) }}</th>
            <td>{{ formatCount(good) }}</td>
            <td>{{ formatCount(total) }}</td>
          </tr>
        </tbody>
      </table>
    </details>
  </template>
</template>
