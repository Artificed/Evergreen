<script setup lang="ts">
import { computed } from "vue";
import { useNow } from "@/lib/use-now";
import { describeQueue } from "@/operator/describe-events";
import { type FailedEvent, type Queue, useSendBack } from "@/operator/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { events, queue } = defineProps<{ events: readonly FailedEvent[]; queue: Queue }>();

const move = useSendBack();
const now = useNow();
const isMoving = computed(() => queue.last_move?.status === "running");
const news = computed(() => describeQueue(queue, events, now.value));
</script>

<template>
  <div class="mt-5">
    <ActionButton
      :busy="move.isPending"
      :disabled="isMoving || queue.waiting === 0"
      waiting="Sending…"
      @click="move.start(undefined)"
    >
      Send everything back
    </ActionButton>
    <p class="not-empty:mt-3" role="status">
      <template v-if="news">{{ news }}</template>
    </p>
    <ErrorText :error="move.error" />
  </div>
</template>
