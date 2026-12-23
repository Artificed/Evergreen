<script setup lang="ts" generic="Data">
import type { Query } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { height, query } = defineProps<{ query: Query<Data>; height: string }>();
defineSlots<{ default: (loaded: { data: Data }) => unknown }>();
</script>

<template>
  <slot v-if="query.data !== undefined" :data="query.data" />
  <div v-else-if="query.error">
    <ErrorText :error="query.error" />
    <ActionButton class="mt-4" look="plain" size="small" @click="query.refetch()">
      Try again
    </ActionButton>
  </div>
  <div v-else aria-busy="true" class="rounded-panel bg-wash" :class="height" />
</template>
