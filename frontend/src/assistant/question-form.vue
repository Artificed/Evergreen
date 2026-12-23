<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed, ref, useId, useTemplateRef } from "vue";
import { useAccount } from "@/account/account-context";
import { invoicesQuery } from "@/api/queries";
import { useLastLoaded } from "@/api/use-last-loaded";
import { examplesFor } from "@/assistant/examples";
import { isWaiting, type Questions, useAsk } from "@/assistant/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { questions } = defineProps<{ questions: Questions }>();

const MOST_CHARACTERS = 500;
const FEW = 5;

const id = useId();
const field = useTemplateRef("field");
const text = ref("");
const ask = useAsk();

const account = useAccount();
const invoices = useLastLoaded(useQuery(() => invoicesQuery(account.me.version)));
const examples = computed(() => examplesFor(account.me, invoices.data ?? []));
const asked = computed(() => new Set(questions.items.map((question) => question.text)));
const isAnswering = computed(() => questions.items.some(isWaiting));
const isBusy = computed(() => ask.isPending || isAnswering.value);

function submit() {
  const question = text.value.trim();
  if (isBusy.value || !question) {
    return;
  }
  ask.start(question, () => {
    text.value = "";
  });
  if (matchMedia("(pointer: coarse)").matches) {
    field.value?.blur();
  }
}

function sendWithEnter(event: KeyboardEvent) {
  if (!event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submit();
  }
}
</script>

<template>
  <div>
    <form class="flex items-end gap-3" @submit.prevent="submit">
      <div class="min-w-0 grow">
        <label :for="id" class="mb-1.5 block">Your question</label>
        <textarea
          :id="id"
          ref="field"
          v-model="text"
          :maxlength="MOST_CHARACTERS"
          class="field-sizing-content block max-h-48 min-h-11 w-full resize-none rounded-button border border-ink px-3 py-2"
          enterkeyhint="send"
          required
          rows="1"
          @keydown.enter="sendWithEnter"
        />
      </div>
      <ActionButton
        :busy="ask.isPending"
        :disabled="isAnswering"
        class="min-w-23"
        type="submit"
        waiting="Asking…"
      >
        Ask
      </ActionButton>
    </form>
    <p v-if="questions.left <= FEW" class="mt-2 text-small text-soft">
      This demo account can ask {{ questions.left }} more
      {{ questions.left === 1 ? "question" : "questions" }}.
    </p>
    <ErrorText :error="ask.error" />
    <ul aria-label="Questions to try" class="mt-3.5 flex flex-wrap gap-2">
      <li v-for="example in examples" :key="example">
        <ActionButton
          :disabled="isBusy || asked.has(example)"
          look="quiet"
          size="small"
          @click="ask.start(example)"
        >
          {{ example }}
        </ActionButton>
      </li>
    </ul>
  </div>
</template>
