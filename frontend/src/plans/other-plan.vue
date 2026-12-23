<script setup lang="ts">
import { computed, ref, useTemplateRef } from "vue";
import { type Me, usePreview } from "@/api/queries";
import ChangePanel from "@/plans/change-panel.vue";
import PlanRow from "@/plans/plan-row.vue";
import type { PaidPlan } from "@/plans/plans";
import SeatField from "@/plans/seat-field.vue";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { me, plan } = defineProps<{ me: Me; plan: PaidPlan }>();
const emit = defineEmits<{ news: [text: string] }>();

const row = useTemplateRef("row");
const preview = usePreview();

const isCurrent = computed(() => me.plan === plan.id);
const seats = ref((isCurrent.value && me.seats) || plan.seats_per_price);
const isOpen = computed(() => !preview.data && me.banner === null && me.ends_at === null);
const isSame = computed(() => isCurrent.value && seats.value === me.seats);

function goBack() {
  preview.reset();
  row.value?.focus();
}
</script>

<template>
  <PlanRow ref="row" :is-current="isCurrent" :plan="plan" :seats="seats">
    <template #controls>
      <template v-if="isOpen">
        <SeatField v-if="plan.seats_per_price > 1" v-model="seats" :step="plan.seats_per_price" />
        <ActionButton
          v-if="!isSame"
          :busy="preview.isPending"
          waiting="Checking the price…"
          @click="preview.start({ plan: plan.id, seats })"
        >
          {{ isCurrent ? "Change seats" : `Change to ${plan.name}` }}
        </ActionButton>
      </template>
    </template>
    <ErrorText :error="preview.error" />
    <ChangePanel
      v-if="preview.data"
      :preview="preview.data"
      class="mt-5"
      takes-focus
      @news="emit('news', $event)"
    >
      <ActionButton look="plain" @click="goBack">Go back</ActionButton>
    </ChangePanel>
  </PlanRow>
</template>
