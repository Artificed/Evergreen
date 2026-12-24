<script setup lang="ts">
import AnswerText from "@/assistant/answer-text.vue";
import AskPerson from "@/assistant/ask-person.vue";
import { describeAnswer } from "@/assistant/describe-answer";
import { isWaiting, type Question } from "@/assistant/queries";
import RefundRequest from "@/assistant/refund-request.vue";
import SuggestedChange from "@/assistant/suggested-change.vue";
import MovingDots from "@/ui/moving-dots.vue";

const { question } = defineProps<{ question: Question; isNewest?: boolean }>();
</script>

<template>
  <article class="grid gap-y-4 border-ink pt-4 pb-6 not-last:border-b">
    <div>
      <h3 class="text-entry whitespace-pre-line wrap-anywhere">{{ question.text }}</h3>
      <p v-if="isWaiting(question)" class="mt-1.5">Looking at your account<MovingDots /></p>
      <AnswerText v-else :text="describeAnswer(question)" class="mt-1.5" />
    </div>
    <template v-if="!isWaiting(question)">
      <SuggestedChange
        v-if="question.suggestion"
        :is-newest="isNewest"
        :suggestion="question.suggestion"
      />
      <RefundRequest v-if="question.refund" :refund="question.refund" />
      <AskPerson v-else :question="question" />
    </template>
  </article>
</template>
