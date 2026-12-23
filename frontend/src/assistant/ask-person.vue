<script setup lang="ts">
import { type Question, useAskPerson } from "@/assistant/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { question } = defineProps<{ question: Question }>();

const send = useAskPerson();
</script>

<template>
  <div v-if="question.person?.answer" class="rounded-panel bg-wash px-5 pt-4 pb-5">
    <h4 class="text-lead">A person answered</h4>
    <p class="mt-1 max-w-[38em] whitespace-pre-line">{{ question.person.answer }}</p>
  </div>
  <div v-else>
    <ActionButton
      :busy="send.isPending"
      :disabled="question.person !== null"
      look="plain"
      size="small"
      waiting="Sending…"
      @click="send.start(question.id)"
    >
      {{ question.person ? "Sent to a person" : "Ask a person" }}
    </ActionButton>
    <p v-if="question.person" class="mt-2.5 max-w-[38em]">
      It's on the operator page now, and the answer will show up here. Nobody watches that page all
      day in this demo, so it can take a while.
    </p>
    <ErrorText :error="send.error" />
  </div>
</template>
