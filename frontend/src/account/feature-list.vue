<script setup lang="ts">
import { computed } from "vue";
import type { Me } from "@/api/queries";
import { FEATURE_NAMES, type Feature, formatProjects, PLANS } from "@/plans/plans";

const { me } = defineProps<{ me: Me }>();

const cheapestWith = (feature: Feature) =>
  PLANS.find(({ features }) => features.includes(feature))?.name;

const rows = computed(() => [
  {
    name: "Projects",
    isOn: true,
    state: `${formatProjects(me.projects)}${me.read_only ? ", read only" : ""}`,
  },
  ...me.features.map(({ allowed, feature, read_only }) => ({
    name: FEATURE_NAMES[feature],
    isOn: allowed,
    state: allowed ? (read_only ? "Read only" : "On") : `Needs ${cheapestWith(feature)}`,
  })),
]);
</script>

<template>
  <dl class="border-b border-rule">
    <div
      v-for="{ isOn, name, state } in rows"
      :key="name"
      :class="{ 'text-soft': !isOn }"
      class="flex justify-between gap-4 border-t border-rule py-2.5"
    >
      <dt>{{ name }}</dt>
      <dd class="numbers">{{ state }}</dd>
    </div>
  </dl>
</template>
