<script setup lang="ts">
import { computed } from "vue";
import { describeAlarm, describeQuiet, withState } from "@/health/describe-health";
import type { Alarm } from "@/health/queries";

const { alarms } = defineProps<{ alarms: readonly Alarm[] }>();

const loud = computed(() => [...withState(alarms, "alarm"), ...withState(alarms, "no_data")]);
</script>

<template>
  <section>
    <h2 class="text-section">Warnings</h2>
    <ul v-if="loud.length > 0" class="mt-6">
      <li v-for="alarm in loud" :key="alarm.name" class="border-t border-ink pt-4 pb-5">
        <h3 class="text-entry" :class="{ 'text-alarm': alarm.state === 'alarm' }">
          {{ alarm.name }}
        </h3>
        <p class="mt-1 max-w-[38em]">{{ alarm.text }}</p>
        <p class="text-small text-soft">{{ describeAlarm(alarm) }}</p>
        <p class="mt-1 text-small"><a :href="alarm.runbook">Runbook for {{ alarm.name }}</a></p>
      </li>
    </ul>
    <p class="mt-3">{{ describeQuiet(alarms) }}</p>
  </section>
</template>
