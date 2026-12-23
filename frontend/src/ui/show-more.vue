<script setup lang="ts">
import type { PagedQuery } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { query } = defineProps<{ query: PagedQuery }>();
</script>

<template>
  <div v-if="query.hasNextPage || (query.data?.pages.length ?? 0) > 1" class="mt-5">
    <ActionButton
      :busy="query.isFetchingNextPage"
      :disabled="!query.hasNextPage"
      look="plain"
      size="small"
      waiting="Loading…"
      @click="query.fetchNextPage()"
    >
      {{ query.hasNextPage ? "Show more" : "That's all" }}
    </ActionButton>
    <ErrorText :error="query.isFetchNextPageError ? query.error : null" />
  </div>
</template>
