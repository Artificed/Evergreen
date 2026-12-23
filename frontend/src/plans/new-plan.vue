<script setup lang="ts">
import { computed, ref } from "vue";
import { type Me, useCheckout } from "@/api/queries";
import { goTo } from "@/lib/leave";
import { useLeaving } from "@/lib/use-leaving";
import PlanRow from "@/plans/plan-row.vue";
import { type PaidPlan, TRIAL_DAYS } from "@/plans/plans";
import SeatField from "@/plans/seat-field.vue";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { me, plan } = defineProps<{ me: Me; plan: PaidPlan }>();

const NO_TRIAL_YET = new Set([null, "incomplete_expired"]);

const seats = ref(plan.seats_per_price);
const checkout = useCheckout();
const isLeaving = useLeaving(checkout);

const label = computed(() => {
  if (isLeaving.value) {
    return "Opening Stripe…";
  }
  return plan.id === "pro" && NO_TRIAL_YET.has(me.status)
    ? `Try ${TRIAL_DAYS} days for free`
    : `Choose ${plan.name}`;
});

const choose = () => checkout.start({ plan: plan.id, seats: seats.value }, ({ url }) => goTo(url));
</script>

<template>
  <PlanRow :plan="plan" :seats="seats">
    <template #controls>
      <SeatField v-if="plan.seats_per_price > 1" v-model="seats" :step="plan.seats_per_price" />
      <ActionButton :busy="isLeaving" @click="choose">{{ label }}</ActionButton>
    </template>
    <ErrorText :error="checkout.error" />
  </PlanRow>
</template>
