<script setup lang="ts">
import { computed } from "vue";

const { name } = defineProps<{ name: string }>();

const parts = computed(() => name.split(/(?<=[._])/));
</script>

<template>
  <template v-for="(part, index) in parts" :key="index"><wbr v-if="index > 0">{{ part }}</template>
</template>
