<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { useAccount } from "@/account/account-context";
import { useLastLoaded } from "@/api/use-last-loaded";
import { questionsQuery } from "@/assistant/queries";
import QuestionForm from "@/assistant/question-form.vue";
import QuestionList from "@/assistant/question-list.vue";
import LoadedSection from "@/ui/loaded-section.vue";

const account = useAccount();
const questions = useLastLoaded(useQuery(() => questionsQuery(account.me.version)));
</script>

<template>
  <section>
    <h2 class="text-section">Ask about your bill</h2>
    <p class="mt-3 max-w-[38em]">
      An AI assistant answers from your own plan, invoices and payments, and every amount and date
      is checked before you see it. It never sees another account and can't change anything by
      itself.
    </p>
    <LoadedSection v-slot="{ data }" :query="questions" height="mt-4 h-28">
      <QuestionForm v-if="data.left > 0" :questions="data" class="mt-4" />
      <p v-else class="mt-4 font-semibold">This demo account has used all of its 20 questions.</p>
      <QuestionList :questions="data.items" />
    </LoadedSection>
  </section>
</template>
