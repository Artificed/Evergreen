<script setup lang="ts">
import { computed } from "vue";
import {
  type Bar,
  describeBar,
  describeBars,
  describeObjective,
  layOutBars,
} from "@/health/describe-health";
import type { Objective } from "@/health/queries";
import { formatDay } from "@/lib/format";

const { objective, until } = defineProps<{ objective: Objective; until: string }>();

const LOOKS: Readonly<Record<Bar["state"], string>> = {
  empty: "h-6 border-soft",
  met: "h-6 border-ink bg-ink",
  missed: "h-9 border-alarm bg-alarm",
};

const result = computed(() => describeObjective(objective));
const bars = computed(() => layOutBars(objective, until));
</script>

<template>
  <h3 class="text-entry">{{ objective.promise }}</h3>
  <p class="mt-1" :class="{ 'text-alarm': result.tone === 'bad' }">{{ result.text }}</p>
  <figure v-if="objective.total > 0" class="mt-4">
    <div :aria-label="describeBars(bars)" class="flex h-9 items-end gap-0.75" role="img">
      <span
        v-for="bar in bars"
        :key="bar.day"
        :class="LOOKS[bar.state]"
        :title="describeBar(bar)"
        class="flex-1 border hover:opacity-60"
      />
    </div>
    <figcaption class="mt-1.5 flex justify-between text-small text-soft">
      <span v-for="bar in [bars[0], bars.at(-1)]" :key="bar?.day">
        {{ bar && formatDay(bar.day) }}
      </span>
    </figcaption>
  </figure>
</template>
