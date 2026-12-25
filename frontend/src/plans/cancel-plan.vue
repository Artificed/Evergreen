<script setup lang="ts">
import {
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "reka-ui";
import { computed } from "vue";
import { type Me, useCancel } from "@/api/queries";
import { formatLongDay } from "@/lib/format";
import { planOf } from "@/plans/plans";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { me } = defineProps<{ me: Me }>();
const emit = defineEmits<{ news: [text: string] }>();

const cancel = useCancel();
const name = computed(() => planOf(me.plan).name);
const ends = computed(() => me.period_ends_at && formatLongDay(me.period_ends_at));
const isDue = computed(() => me.next_payment_at !== me.period_ends_at);

const confirm = () =>
  cancel.start(undefined, () => emit("news", `Stripe is cancelling ${name.value}`));
</script>

<template>
  <AlertDialogRoot>
    <AlertDialogTrigger as-child>
      <ActionButton look="plain">Cancel {{ name }}</ActionButton>
    </AlertDialogTrigger>
    <AlertDialogPortal>
      <AlertDialogOverlay class="fixed inset-0 bg-ink/55" />
      <AlertDialogContent
        class="fixed inset-x-4 bottom-4 mx-auto max-w-md animate-appear rounded-panel bg-paper p-6 motion-reduce:animate-none sm:top-1/4 sm:bottom-auto"
        @escape-key-down="cancel.isPending && $event.preventDefault()"
      >
        <AlertDialogTitle class="text-section">Cancel {{ name }}?</AlertDialogTitle>
        <AlertDialogDescription class="mt-3">
          You keep everything in {{ name }} until {{ ends }} and move to Free after that.
          <template v-if="isDue">This month is still billed.</template>
        </AlertDialogDescription>
        <div class="mt-6 flex flex-wrap gap-3">
          <ActionButton :busy="cancel.isPending" waiting="Cancelling…" @click="confirm">
            Cancel {{ name }}
          </ActionButton>
          <AlertDialogCancel as-child>
            <ActionButton :disabled="cancel.isPending" look="plain">Keep {{ name }}</ActionButton>
          </AlertDialogCancel>
        </div>
        <ErrorText :error="cancel.error" />
      </AlertDialogContent>
    </AlertDialogPortal>
  </AlertDialogRoot>
</template>
