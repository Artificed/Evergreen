<script setup lang="ts">
import { computed, useTemplateRef } from "vue";
import { focusInView } from "@/lib/focus-in-view";
import { formatList, formatMoney } from "@/lib/format";
import { formatProjects, inSentence, monthlyPrice, type Plan } from "@/plans/plans";

const { plan, seats = 1 } = defineProps<{ plan: Plan; isCurrent?: boolean; seats?: number }>();

const heading = useTemplateRef<HTMLHeadingElement>("heading");

const hasSeats = computed(() => plan.seats_per_price > 1);

const price = computed(() => {
  const cents = monthlyPrice(plan, seats);
  const monthly = `${formatMoney(cents)} a month`;
  if (hasSeats.value) {
    return `${monthly} for ${seats} seats`;
  }
  return cents > 0 ? monthly : "$0";
});

const included = computed(() => {
  const all = [`${formatProjects(plan.projects)} projects`, ...plan.features.map(inSentence)];
  const step = `Every ${plan.seats_per_price} seats cost ${formatMoney(plan.monthly_cents)}.`;
  return hasSeats.value ? `${formatList(all)}. ${step}` : formatList(all);
});

defineExpose({ focus: () => focusInView(heading.value) });
</script>

<template>
  <li class="border-t border-rule py-5 first:border-ink last:border-b">
    <div class="grid gap-x-8 gap-y-3.5 md:grid-cols-[minmax(0,1fr)_auto] md:items-center">
      <div>
        <h3 ref="heading" class="flex scroll-mt-6 flex-wrap items-baseline gap-x-3.5" tabindex="-1">
          <span class="text-section">{{ plan.name }}</span>
          <span class="numbers font-normal">{{ price }}</span>
          <span v-if="isCurrent">Your plan</span>
        </h3>
        <p class="mt-0.5 text-soft">{{ included }}</p>
      </div>
      <div class="flex gap-3 empty:hidden max-sm:flex-col max-sm:items-start sm:items-center">
        <slot name="controls" />
      </div>
    </div>
    <slot />
  </li>
</template>
