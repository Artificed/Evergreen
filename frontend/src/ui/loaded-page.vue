<script setup lang="ts" generic="Data">
import { explain } from "@/api/problem";
import type { Query } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import MessagePage from "@/ui/message-page.vue";
import type { PageNames } from "@/ui/page-names";

const { names, query } = defineProps<{ names: PageNames; query: Query<Data> }>();
defineSlots<{ default: (loaded: { data: Data }) => unknown }>();
</script>

<template>
  <slot v-if="query.data !== undefined" :data="query.data" />
  <MessagePage
    v-else-if="query.error"
    :text="explain(query.error)"
    :title="names.trouble"
    tone="bad"
  >
    <ActionButton @click="query.refetch()">Try again</ActionButton>
  </MessagePage>
  <main v-else aria-busy="true" class="page-width pt-[clamp(2.25rem,5vw,3.75rem)] pb-24">
    <p class="sr-only" role="status">{{ names.loading }}</p>
    <div class="h-13 max-w-xl rounded-panel bg-wash" />
    <div class="mt-4 h-6 max-w-2xl rounded-panel bg-wash" />
    <div v-if="names.hasChart" class="mt-20 h-62 rounded-panel bg-wash" />
  </main>
</template>
