<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { useAccount } from "@/account/account-context";
import { invoicesQuery } from "@/api/queries";
import { useLastLoaded } from "@/api/use-last-loaded";
import { examplesFor } from "@/assistant/examples";
import type { Question } from "@/assistant/queries";
import ActionButton from "@/ui/action-button.vue";

const { questions } = defineProps<{ questions: readonly Question[]; isBusy: boolean }>();
const emit = defineEmits<{ ask: [question: string] }>();

const account = useAccount();
const invoices = useLastLoaded(useQuery(() => invoicesQuery(account.me.version)));
const examples = computed(() => examplesFor(account.me, invoices.data ?? []));
const asked = computed(() => new Set(questions.map(({ text }) => text)));
</script>

<template>
  <ul aria-label="Questions to try" class="flex flex-wrap gap-2">
    <li v-for="example in examples" :key="example">
      <ActionButton
        :disabled="isBusy || asked.has(example)"
        look="quiet"
        size="small"
        @click="emit('ask', example)"
      >
        {{ example }}
      </ActionButton>
    </li>
  </ul>
</template>
