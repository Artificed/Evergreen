<script setup lang="ts">
import { computed } from "vue";
import type { PolledQuery } from "@/api/queries";

const { query } = defineProps<{ query: PolledQuery<unknown> }>();

const isLost = computed(() => query.error !== null || query.failureCount > 1);
</script>

<template>
  <div class="fixed inset-x-0 bottom-0" role="status">
    <p
      v-if="isLost"
      class="grid min-h-(--floor) place-items-center bg-ink px-5 py-3 text-center text-small text-paper"
      data-no-updates
    >
      The page can't get updates right now, so this can be out of date. It keeps trying.
    </p>
  </div>
</template>
