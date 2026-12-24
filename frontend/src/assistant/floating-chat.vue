<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { DialogRoot, DialogTrigger } from "reka-ui";
import { ref, watch } from "vue";
import { useAccount } from "@/account/account-context";
import { useLastLoaded } from "@/api/use-last-loaded";
import { isChatOpen } from "@/assistant/chat";
import ChatPanel from "@/assistant/chat-panel.vue";
import { questionsQuery } from "@/assistant/queries";
import { useMedia } from "@/lib/use-media";
import ActionButton from "@/ui/action-button.vue";

const account = useAccount();
const questions = useLastLoaded(useQuery(() => questionsQuery(account.me.version)));
const isSmall = useMedia("(width < 40rem), (height < 30rem)");

const wasOpen = isChatOpen.value;
const hasPanel = ref(wasOpen);

watch(isChatOpen, () => {
  hasPanel.value = true;
});
</script>

<template>
  <DialogRoot v-model:open="isChatOpen" :modal="isSmall" :unmount-on-hide="false">
    <aside aria-label="Assistant">
      <DialogTrigger as-child>
        <ActionButton
          :class="{ invisible: isChatOpen }"
          class="fixed right-4 bottom-(--floor) mb-4 ring-4 ring-paper sm:right-6 sm:mb-6"
        >
          Ask about your bill
        </ActionButton>
      </DialogTrigger>
    </aside>
    <ChatPanel v-if="hasPanel" :is-small="isSmall" :questions="questions" :was-open="wasOpen" />
  </DialogRoot>
</template>
