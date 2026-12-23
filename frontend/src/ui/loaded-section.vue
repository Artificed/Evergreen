<script setup lang="ts" generic="Data">
import type { Query } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";
import { useTrouble } from "@/ui/use-trouble";

const { height, query } = defineProps<{ query: Query<Data>; height: string }>();
defineSlots<{ default: (loaded: { data: Data }) => unknown }>();

const trouble = useTrouble(() => query);
</script>

<template>
  <slot v-if="query.data !== undefined" :data="query.data" />
  <div v-else-if="trouble">
    <ErrorText :error="trouble" />
    <ActionButton
      :busy="query.isFetching"
      class="mt-4"
      look="plain"
      size="small"
      waiting="Trying again…"
      @click="query.refetch()"
    >
      Try again
    </ActionButton>
  </div>
  <div v-else aria-busy="true" class="rounded-panel bg-wash" :class="height" />
</template>
