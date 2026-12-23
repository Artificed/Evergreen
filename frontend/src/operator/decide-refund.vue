<script setup lang="ts">
import { computed, ref, useId } from "vue";
import { nameRefund } from "@/assistant/describe-answer";
import type { Refund } from "@/assistant/queries";
import { formatMoney } from "@/lib/format";
import { useDecideOwnRefund, useDecideRefund } from "@/operator/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { customerId, onlyMe, refund } = defineProps<{
  customerId: string;
  onlyMe: boolean;
  refund: Refund;
}>();
const emit = defineEmits<{ done: [text: string] }>();

const MOST_CHARACTERS = 300;

const id = useId();
const note = ref("");
const decision = onlyMe ? useDecideOwnRefund() : useDecideRefund();
const money = computed(() => formatMoney(refund.amount, refund.currency));

function decide(approved: boolean) {
  const wanted = {
    customer_id: customerId,
    invoice_id: refund.invoice_id,
    approved,
    note: note.value.trim(),
  };
  decision.start(wanted, () =>
    emit(
      "done",
      approved
        ? `You approved the refund. Stripe sends the ${money.value} back in a few seconds.`
        : `You rejected the refund, so the ${money.value} stay paid.`,
    ),
  );
}
</script>

<template>
  <div class="rounded-panel bg-wash px-5 pt-4 pb-5">
    <h4 class="text-lead">{{ nameRefund(refund) }}</h4>
    <div v-if="!onlyMe" class="mt-2 max-w-[34em]">
      <label :for="id" class="mb-1.5 block">Note for the customer, if you like</label>
      <input
        :id="id"
        v-model="note"
        :maxlength="MOST_CHARACTERS"
        autocomplete="off"
        class="min-h-11 w-full rounded-button border border-ink bg-paper px-3"
        type="text"
      >
    </div>
    <div class="mt-3.5 flex flex-wrap gap-3">
      <ActionButton
        :busy="decision.running?.approved === true"
        :disabled="decision.isPending"
        waiting="Approving…"
        @click="decide(true)"
      >
        Give {{ money }} back
      </ActionButton>
      <ActionButton
        :busy="decision.running?.approved === false"
        :disabled="decision.isPending"
        look="plain"
        waiting="Rejecting…"
        @click="decide(false)"
      >
        Reject
      </ActionButton>
    </div>
    <ErrorText :error="decision.error" />
  </div>
</template>
