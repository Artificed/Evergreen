<script setup lang="ts">
import { computed } from "vue";
import { describeAlarm, withState } from "@/health/describe-health";
import type { Alarm } from "@/health/queries";

const { alarms } = defineProps<{ alarms: readonly Alarm[] }>();

const shown = computed(() => [...withState(alarms, "alarm"), ...withState(alarms, "no_data")]);
</script>

<template>
  <section v-if="shown.length > 0">
    <h2 class="text-section">Warnings</h2>
    <ul class="mt-6">
      <li v-for="alarm in shown" :key="alarm.name" class="border-t border-ink pt-4 pb-5">
        <h3 class="text-lead" :class="{ 'text-alarm': alarm.state === 'alarm' }">
          {{ alarm.name }}
        </h3>
        <p class="mt-1 max-w-[38em]">{{ alarm.text }}</p>
        <p class="text-small text-soft">{{ describeAlarm(alarm) }}</p>
        <p class="mt-1 text-small"><a :href="alarm.runbook">Runbook for {{ alarm.name }}</a></p>
      </li>
    </ul>
  </section>
</template>
