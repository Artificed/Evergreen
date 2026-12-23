<script setup lang="ts">
import { RouterLink } from "vue-router";
import { type ButtonStyle, buttonStyle } from "@/ui/button-style";

const { look = "solid" } = defineProps<Pick<ButtonStyle, "look">>();
</script>

<template>
  <RouterLink :class="buttonStyle({ look })" to="/operator">Back to the operator page</RouterLink>
</template>
