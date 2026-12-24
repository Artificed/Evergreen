<script setup lang="ts" generic="Data">
import { explain } from "@/api/problem";
import type { PolledQuery } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ConnectionNotice from "@/ui/connection-notice.vue";
import MessagePage from "@/ui/message-page.vue";
import { useTrouble } from "@/ui/use-trouble";

const { names, query } = defineProps<{
  names: { loading: string; trouble: string; hasChart?: boolean };
  query: PolledQuery<Data>;
}>();
defineSlots<{ default: (loaded: { data: Data }) => unknown }>();

const trouble = useTrouble(() => query);
</script>

<template>
  <template v-if="query.data !== undefined">
    <slot :data="query.data" />
    <ConnectionNotice :query="query" />
  </template>
  <MessagePage v-else-if="trouble" :text="explain(trouble)" :title="names.trouble" tone="bad">
    <ActionButton :busy="query.isFetching" waiting="Trying again…" @click="query.refetch()">
      Try again
    </ActionButton>
  </MessagePage>
  <main v-else aria-busy="true" class="page-width pt-[clamp(2.25rem,5vw,3.75rem)] pb-24">
    <p class="sr-only" role="status">{{ names.loading }}</p>
    <div class="h-13 max-w-xl rounded-panel bg-wash" />
    <div class="mt-4 h-6 max-w-2xl rounded-panel bg-wash" />
    <div v-if="names.hasChart" class="mt-20 h-62 rounded-panel bg-wash" />
  </main>
</template>
