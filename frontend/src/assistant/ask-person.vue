<script setup lang="ts">
import { RouterLink } from "vue-router";
import { type Question, useAskPerson } from "@/assistant/queries";
import ActionButton from "@/ui/action-button.vue";
import { buttonStyle } from "@/ui/button-style";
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
    <div class="flex flex-wrap gap-3">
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
      <RouterLink
        v-if="question.person"
        :class="buttonStyle({ look: 'plain', size: 'small' })"
        to="/operator"
      >
        Answer it on the operator page
      </RouterLink>
    </div>
    <ErrorText :error="send.error" />
  </div>
</template>
