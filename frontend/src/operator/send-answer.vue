<script setup lang="ts">
import { ref, useId } from "vue";
import { useAnswerOwnQuestion, useAnswerQuestion } from "@/operator/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { customerId, onlyMe, questionId } = defineProps<{
  customerId: string;
  onlyMe: boolean;
  questionId: string;
}>();
const emit = defineEmits<{ done: [text: string] }>();

const MAX_LENGTH = 2_000;

const id = useId();
const text = ref("");
const answer = onlyMe ? useAnswerOwnQuestion() : useAnswerQuestion();
const news = onlyMe
  ? "Your answer is on your account page now."
  : "The customer can see your answer now.";

function send() {
  const wanted = { customer_id: customerId, question_id: questionId, text: text.value.trim() };
  if (wanted.text) {
    answer.start(wanted, () => emit("done", news));
  }
}
</script>

<template>
  <form @submit.prevent="send">
    <label :for="id" class="mb-1.5 block">Your answer</label>
    <textarea
      :id="id"
      v-model="text"
      :maxlength="MAX_LENGTH"
      class="field-sizing-content block min-h-20 w-full max-w-[38em] rounded-button border border-ink px-3 py-2"
      required
      rows="2"
    />
    <ActionButton :busy="answer.isPending" class="mt-3" type="submit" waiting="Sending…">
      Send the answer
    </ActionButton>
    <ErrorText :error="answer.error" />
  </form>
</template>
