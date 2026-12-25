<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { DialogRoot, DialogTrigger } from "reka-ui";
import { ref, watch } from "vue";
import { useAccount } from "@/account/account-context";
import { useLastLoaded } from "@/api/use-last-loaded";
import { isChatOpen, useChat } from "@/assistant/chat";
import ChatPanel from "@/assistant/chat-panel.vue";
import { questionsQuery } from "@/assistant/queries";
import { useUnseen } from "@/assistant/use-unseen";
import { useMedia } from "@/lib/use-media";
import ActionButton from "@/ui/action-button.vue";

const account = useAccount();
const questions = useLastLoaded(useQuery(() => questionsQuery(account.me.version)));
const unseen = useUnseen(() => questions.data?.items);
const isSmall = useMedia("(width < 40rem), (height < 30rem)");
const { close, open } = useChat();

const wasOpen = isChatOpen.value;
const hasPanel = ref(wasOpen);

watch(isChatOpen, () => {
  hasPanel.value = true;
});
</script>

<template>
  <DialogRoot
    :modal="isSmall"
    :open="isChatOpen"
    :unmount-on-hide="false"
    @update:open="$event ? open() : close()"
  >
    <aside aria-label="Assistant">
      <DialogTrigger as-child>
        <ActionButton
          :class="{ invisible: isChatOpen }"
          class="fixed right-4 bottom-(--floor) mb-4 ring-4 ring-paper sm:right-6 sm:mb-6"
          look="plain"
        >
          <span>Ask <span class="max-sm:sr-only">about your bill</span></span>
          {{ " " }}
          <span
            v-if="unseen > 0"
            class="ml-2.5 rounded-button bg-ink px-1.5 text-paper max-sm:absolute max-sm:-top-3 max-sm:-right-2"
          >
            {{ unseen }} <span class="max-sm:sr-only">new</span>
          </span>
        </ActionButton>
      </DialogTrigger>
      <p class="sr-only" role="status">
        {{ unseen > 0 ? "The assistant has something new for you." : "" }}
      </p>
    </aside>
    <ChatPanel v-if="hasPanel" :is-small="isSmall" :questions="questions" :was-open="wasOpen" />
  </DialogRoot>
</template>
