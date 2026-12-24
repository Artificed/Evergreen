<script setup lang="ts">
import { computed } from "vue";
import DayBars from "@/health/day-bars.vue";
import { describeObjective, layOutBars } from "@/health/describe-health";
import type { Objective } from "@/health/queries";

const { objective, until } = defineProps<{ objective: Objective; until: string }>();

const result = computed(() => describeObjective(objective));
</script>

<template>
  <h3 class="text-entry">{{ objective.promise }}</h3>
  <p class="mt-1" :class="{ 'text-alarm': result.tone === 'bad' }">{{ result.text }}</p>
  <DayBars v-if="objective.total > 0" :bars="layOutBars(objective, until)" class="mt-4" />
</template>
