<script setup lang="ts">
import { computed } from "vue";
import AskedQuestion from "@/assistant/asked-question.vue";
import type { Question } from "@/assistant/queries";

const { questions } = defineProps<{ questions: readonly Question[] }>();

const newest = computed(() => questions[0]);
const earlier = computed(() => questions.slice(1));
</script>

<template>
  <div>
    <div aria-live="polite" class="not-empty:mt-6">
      <AskedQuestion v-if="newest" :key="newest.id" :question="newest" is-newest />
    </div>
    <details v-if="earlier.length > 0" class="border-t border-ink pt-3">
      <summary class="w-fit cursor-pointer text-small text-soft hover:text-ink">
        {{ earlier.length === 1 ? "One earlier question" : `${earlier.length} earlier questions` }}
      </summary>
      <AskedQuestion
        v-for="question in earlier"
        :key="question.id"
        :question="question"
        class="mt-3"
      />
    </details>
  </div>
</template>
