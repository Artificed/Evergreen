<script setup lang="ts">
import { toDate } from "@/chart/days";
import { formatLongDay, formatShortDay } from "@/lib/format";

const { day, time } = defineProps<{ day: number | null; time: string | null }>();
</script>

<template>
  <div class="flex gap-2.5 text-small lg:row-span-2 lg:flex-col lg:gap-0">
    <h3 v-if="day !== null">
      <span class="sr-only">{{ formatLongDay(toDate(day)) }}</span>
      <span aria-hidden="true">{{ formatShortDay(toDate(day)) }}</span>
    </h3>
    <p v-if="time" class="numbers text-soft">{{ time }}</p>
  </div>
</template>
