<script setup lang="ts">
import { computed, onMounted, useTemplateRef } from "vue";
import { type ChangePreview, useChangePlan } from "@/api/queries";
import { focusInView } from "@/lib/focus-in-view";
import { formatMoney } from "@/lib/format";
import { nameWithSeats } from "@/plans/plans";
import ActionButton from "@/ui/action-button.vue";
import { buttonStyle } from "@/ui/button-style";
import ErrorText from "@/ui/error-text.vue";

const { preview, takesFocus } = defineProps<{ preview: ChangePreview; takesFocus: boolean }>();
const emit = defineEmits<{ news: [text: string] }>();
defineSlots<{ default: (state: { hasFailed: boolean }) => unknown }>();

const heading = useTemplateRef<HTMLHeadingElement>("heading");
const change = useChangePlan();

const name = computed(() => nameWithSeats(preview.plan, preview.seats));
const money = (cents: number) => formatMoney(cents, preview.currency);

const isPaid = computed(() => preview.due_today > 0);
const isDone = computed(() => change.data?.status === "done");
const waiting = computed(() => {
  if (isDone.value) {
    return "Waiting for Stripe…";
  }
  return isPaid.value ? "Paying…" : "Changing…";
});

const pay = () =>
  change.start(preview, ({ status }) => {
    if (status === "done") {
      emit("news", `Stripe is confirming ${name.value}`);
    }
  });

onMounted(() => {
  if (takesFocus) {
    focusInView(heading.value);
  }
});
</script>

<template>
  <section class="rounded-panel bg-wash p-5 sm:p-6">
    <h4 ref="heading" class="scroll-mt-9 text-lead" tabindex="-1">
      {{ isPaid ? `You pay ${money(preview.due_today)} today` : "You pay nothing today" }}
    </h4>
    <p class="mt-1">
      <template v-if="preview.credit > 0">
        {{ money(preview.credit) }} is left over and lowers your next payments.
      </template>
      <template v-if="preview.credit < 0">
        {{ money(-preview.credit) }} comes on top of your next payment.
      </template>
      <template v-if="preview.ends_trial"> Your trial ends today. </template>
      {{ name }} costs {{ money(preview.monthly_price) }} a month after that.
    </p>
    <table class="numbers mt-4 w-full max-w-2xl border-b border-rule">
      <caption class="sr-only">
        How the price for today is made up
      </caption>
      <tbody>
        <tr
          v-for="{ amount, description } in preview.lines"
          :key="description"
          class="border-t border-rule align-top"
        >
          <th class="py-2 pr-6 text-left font-normal" scope="row">{{ description }}</th>
          <td class="py-2 text-right whitespace-nowrap">{{ money(amount) }}</td>
        </tr>
      </tbody>
    </table>
    <template v-if="change.data?.status === 'payment_needed'">
      <p class="mt-4 max-w-[34em] text-alarm" role="alert">
        Your card was declined, so your plan stays as it was. It changes as soon as the invoice is
        paid.
      </p>
      <a
        v-if="change.data.payment_url"
        :class="buttonStyle()"
        :href="change.data.payment_url"
        class="mt-5"
        rel="noreferrer"
        target="_blank"
      >
        Pay on Stripe's page
      </a>
    </template>
    <div v-else class="mt-6 flex flex-wrap gap-3 max-sm:flex-col max-sm:items-start">
      <ActionButton :busy="change.isPending || isDone" :waiting="waiting" @click="pay">
        {{ isPaid ? `Pay ${money(preview.due_today)} and change` : `Change to ${name}` }}
      </ActionButton>
      <slot :has-failed="change.error !== null" />
    </div>
    <ErrorText :error="change.error" />
  </section>
</template>
