<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";
import { whyNoAnswer } from "@/assistant/describe-answer";
import { formatAgo } from "@/lib/format";
import { useNow } from "@/lib/use-now";
import DecideRefund from "@/operator/decide-refund.vue";
import { shortId } from "@/operator/describe-customer";
import type { WaitingRequest } from "@/operator/queries";
import SendAnswer from "@/operator/send-answer.vue";

const { request } = defineProps<{ request: WaitingRequest; onlyMe: boolean }>();
const emit = defineEmits<{ done: [text: string] }>();

const now = useNow();
const question = computed(() => request.question);
const refund = computed(() => question.value.refund);
</script>

<template>
  <article class="grid gap-x-8 gap-y-2.5 md:grid-cols-[7rem_minmax(0,1fr)]">
    <div>
      <RouterLink :to="`/operator/customers/${request.customer_id}`" class="text-entry">
        {{ shortId(request.customer_id) }}
      </RouterLink>
      <p class="text-small text-soft">
        {{ formatAgo(question.person?.sent_at ?? question.asked_at, now) }}
      </p>
    </div>
    <div class="wrap-anywhere">
      <h3 class="text-entry whitespace-pre-line">{{ question.text }}</h3>
      <p class="mt-1.5 max-w-[38em] whitespace-pre-line">
        <template v-if="question.answer">
          <span class="text-soft">The assistant answered:</span>
          {{ question.answer }}
        </template>
        <template v-else>{{ whyNoAnswer(question) }}</template>
      </p>
      <details v-if="request.facts" class="mt-3">
        <summary class="w-fit cursor-pointer text-small text-soft hover:text-ink">
          What the assistant knew about the account
        </summary>
        <p class="mt-2 max-w-[44em] text-small whitespace-pre-wrap">{{ request.facts }}</p>
      </details>
      <DecideRefund
        v-if="refund"
        :customer-id="request.customer_id"
        :only-me="onlyMe"
        :refund="refund"
        class="mt-4"
        @done="emit('done', $event)"
      />
      <p v-else-if="onlyMe" class="mt-4 max-w-[38em]">
        Only an operator can answer it, and the answer shows up on your account page.
      </p>
      <SendAnswer
        v-else
        :customer-id="request.customer_id"
        :question-id="question.id"
        class="mt-4"
        @done="emit('done', $event)"
      />
    </div>
  </article>
</template>
