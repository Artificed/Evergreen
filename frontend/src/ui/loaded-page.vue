<script setup lang="ts" generic="Data">
import { explain } from "@/api/problem";
import type { Query } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import MessagePage from "@/ui/message-page.vue";
import type { PageNames } from "@/ui/page-names";
import { useTrouble } from "@/ui/use-trouble";

const { names, query } = defineProps<{ names: PageNames; query: Query<Data> }>();
defineSlots<{ default: (loaded: { data: Data }) => unknown }>();

const trouble = useTrouble(() => query);
</script>

<template>
  <slot v-if="query.data !== undefined" :data="query.data" />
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
