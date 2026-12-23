<script setup lang="ts">
import { computed, useTemplateRef } from "vue";
import { formatList, formatMoney } from "@/lib/format";
import { formatProjects, inSentence, monthlyPrice, type Plan } from "@/plans/plans";

const { plan, seats = 1 } = defineProps<{ plan: Plan; isCurrent?: boolean; seats?: number }>();

const heading = useTemplateRef<HTMLHeadingElement>("heading");

const price = computed(() => {
  const cents = monthlyPrice(plan, seats);
  return cents > 0 ? `${formatMoney(cents)} a month` : "$0";
});

const included = computed(() =>
  formatList([`${formatProjects(plan.projects)} projects`, ...plan.features.map(inSentence)]),
);

defineExpose({ focus: () => heading.value?.focus() });
</script>

<template>
  <li class="border-t border-rule py-5 first:border-ink last:border-b">
    <div class="grid gap-x-8 gap-y-3.5 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
      <div>
        <h3 ref="heading" class="flex flex-wrap items-baseline gap-x-3.5" tabindex="-1">
          <span class="text-section">{{ plan.name }}</span>
          <span class="numbers font-normal">{{ price }}</span>
          <span v-if="isCurrent">Your plan</span>
        </h3>
        <p class="mt-0.5 text-soft">{{ included }}</p>
      </div>
      <div class="flex flex-wrap items-center gap-3 empty:hidden"><slot name="controls" /></div>
    </div>
    <slot />
  </li>
</template>
