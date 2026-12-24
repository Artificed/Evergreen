<script setup lang="ts">
import { computed } from "vue";
import AskedQuestion from "@/assistant/asked-question.vue";
import type { Question } from "@/assistant/queries";

const { questions } = defineProps<{ questions: readonly Question[] }>();

const newest = computed(() => questions[0]);
const oldestFirst = computed(() => questions.toReversed());
</script>

<template>
  <div aria-label="Your questions" class="border-ink not-last:not-empty:border-b" role="log">
    <AskedQuestion
      v-for="question in oldestFirst"
      :key="question.id"
      :is-newest="question === newest"
      :question="question"
    />
  </div>
</template>
