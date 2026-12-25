<script setup lang="ts">
import { computed } from "vue";
import { explain, Problem } from "@/api/problem";

const { error } = defineProps<{ error: Error | null }>();

const reference = computed(() =>
  error instanceof Problem && error.status >= 500 ? error.requestId : null,
);
</script>

<template>
  <p v-if="error" class="order-last mt-3 basis-full text-alarm" role="alert">
    {{ explain(error) }}
    <span v-if="reference" class="block text-small">Reference: {{ reference }}</span>
  </p>
</template>
