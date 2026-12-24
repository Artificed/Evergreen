<script setup lang="ts">
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogTitle,
} from "reka-ui";
import { computed, useTemplateRef } from "vue";
import type { Query } from "@/api/queries";
import { isWaiting, type Questions, useAsk } from "@/assistant/queries";
import QuestionExamples from "@/assistant/question-examples.vue";
import QuestionForm from "@/assistant/question-form.vue";
import QuestionList from "@/assistant/question-list.vue";
import { useNewestInView } from "@/assistant/use-newest-in-view";
import ActionButton from "@/ui/action-button.vue";
import LoadedSection from "@/ui/loaded-section.vue";

const { isSmall, questions, wasOpen } = defineProps<{
  questions: Query<Questions>;
  isSmall: boolean;
  wasOpen: boolean;
}>();

const WHOLE_SCREEN = "inset-x-0 top-0 bottom-(--floor)";
const CORNER =
  "top-6 right-6 bottom-(--floor) mt-auto mb-6 max-h-160 w-96 rounded-panel border border-ink";

const title = useTemplateRef<HTMLHeadingElement>("title");
const form = useTemplateRef("form");
const conversation = useTemplateRef<HTMLDivElement>("conversation");
const ask = useAsk();
const isBusy = computed(() => ask.isPending || Boolean(questions.data?.items.some(isWaiting)));
let staysOnPage = wasOpen && !isSmall;

useNewestInView(conversation, () => questions.data?.items[0]?.id);

function takeFocus() {
  if (staysOnPage) {
    staysOnPage = false;
  } else if (form.value && !matchMedia("(pointer: coarse)").matches) {
    form.value.focus();
  } else {
    title.value?.focus();
  }
}
</script>

<template>
  <DialogPortal>
    <DialogOverlay class="fixed inset-0" />
    <DialogContent
      :class="isSmall ? WHOLE_SCREEN : CORNER"
      class="fixed flex animate-appear flex-col bg-paper motion-reduce:animate-none"
      @interact-outside.prevent
      @open-auto-focus.prevent="takeFocus"
    >
      <div class="flex items-center justify-between gap-4 border-b border-ink px-5 py-3">
        <DialogTitle as-child>
          <h2 ref="title" class="text-section" tabindex="-1">Ask about your bill</h2>
        </DialogTitle>
        <DialogClose as-child>
          <ActionButton look="quiet" size="small">Close</ActionButton>
        </DialogClose>
      </div>
      <div ref="conversation" class="relative min-h-0 grow overflow-y-auto overscroll-contain px-5">
        <DialogDescription class="border-b border-ink pt-4 pb-5">
          An AI assistant answers from your own plan, invoices and payments, and every amount and
          date is checked before you see it. It never sees another account and can't change anything
          by itself.
        </DialogDescription>
        <LoadedSection v-slot="{ data }" :query="questions" height="my-5 h-28">
          <QuestionList :questions="data.items" />
          <QuestionExamples
            v-if="data.left > 0"
            :is-busy="isBusy"
            :questions="data.items"
            class="py-5"
            @ask="ask.start($event)"
          />
        </LoadedSection>
      </div>
      <div v-if="questions.data" class="border-t border-ink px-5 pt-3 pb-5">
        <QuestionForm
          v-if="questions.data.left > 0"
          ref="form"
          :ask="ask"
          :is-busy="isBusy"
          :left="questions.data.left"
        />
        <p v-else class="font-semibold">This demo account has used all of its 20 questions.</p>
      </div>
    </DialogContent>
  </DialogPortal>
</template>
