<script setup lang="ts">
import { computed } from "vue";
import { describeAccount } from "@/account/describe-account";
import PortalButton from "@/account/portal-button.vue";
import { type Me, type Skip, useSkip } from "@/api/queries";
import FailPayment from "@/demo/fail-payment.vue";
import { formatLongDay, formatMoney } from "@/lib/format";
import { planOf } from "@/plans/plans";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";
import MovingDots from "@/ui/moving-dots.vue";

const { me } = defineProps<{ me: Me }>();

const DAYS: readonly { skip: Skip; label: string }[] = [
  { skip: "day", label: "Skip 1 day" },
  { skip: "week", label: "Skip 7 days" },
];

const time = useSkip();
const isBusy = computed(() => me.moving_to !== null || time.isPending);
const willFail = computed(() => me.next_payment_fails && me.banner === null);
const hasPayment = computed(() => me.next_payment_at !== null && me.ends_at === null);
const isCovered = computed(() => hasPayment.value && me.next_payment_amount === 0);

const jumps = computed(() => {
  if (me.ends_at) {
    const label = `Skip to the end of ${planOf(me.plan).name}`;
    return [...DAYS, { skip: "renewal" as const, label }];
  }
  return hasPayment.value
    ? [...DAYS, { skip: "renewal" as const, label: "Skip to the next payment" }]
    : DAYS;
});
</script>

<template>
  <section aria-label="Time machine" class="pt-6">
    <div role="status">
      <template v-if="me.moving_to">
        <p class="text-lead font-semibold">
          Moving to {{ formatLongDay(me.moving_to) }}<MovingDots />
        </p>
        <p>Stripe works through every day until then. This can take a minute or two.</p>
      </template>
      <p v-else-if="time.isPending" class="text-lead font-semibold">Skipping ahead…</p>
      <template v-else>
        <p class="text-lead font-semibold">Today is {{ formatLongDay(me.now) }}</p>
        <p v-if="willFail">
          Your card will be declined next time.
          <template v-if="hasPayment">Skip to the next payment to see what happens.</template>
        </p>
        <p v-else-if="me.banner" class="sm:hidden">
          {{ describeAccount(me).title }}. You can fix your card at the top of the page.
        </p>
      </template>
    </div>
    <div class="mt-3.5 flex flex-wrap items-start gap-3">
      <ActionButton
        v-for="{ label, skip } in jumps"
        :key="skip"
        :busy="time.running === skip"
        :disabled="isBusy"
        @click="time.start(skip)"
      >
        {{ label }}
      </ActionButton>
      <PortalButton v-if="willFail" look="plain">Use a working card</PortalButton>
      <FailPayment v-else-if="hasPayment" :disabled="isBusy" />
    </div>
    <p v-if="isCovered" class="mt-3">
      Making the next payment fail also uses up your credit of {{ formatMoney(me.credit) }}.
    </p>
    <ErrorText :error="time.error" />
  </section>
</template>
