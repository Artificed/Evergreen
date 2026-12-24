<script setup lang="ts">
import { ref, useId, useTemplateRef } from "vue";
import type { useAsk } from "@/assistant/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { ask, isBusy } = defineProps<{
  ask: ReturnType<typeof useAsk>;
  isBusy: boolean;
  left: number;
}>();

const MOST_CHARACTERS = 500;
const FEW = 5;

const id = useId();
const field = useTemplateRef("field");
const text = ref("");

defineExpose({ focus: () => field.value?.focus() });

function submit() {
  const question = text.value.trim();
  if (isBusy || !question) {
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
        :disabled="isBusy"
        class="min-w-23"
        type="submit"
        waiting="Asking…"
      >
        Ask
      </ActionButton>
    </form>
    <p v-if="left <= FEW" class="mt-2 text-small text-soft">
      This demo account can ask {{ left }} more {{ left === 1 ? "question" : "questions" }}.
    </p>
    <ErrorText :error="ask.error" />
  </div>
</template>
