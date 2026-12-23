<script setup lang="ts">
const DELAYS = ["0s", "0.25s", "0.5s"];
</script>

<template>
  <span aria-hidden="true">
    <span
      v-for="delay in DELAYS"
      :key="delay"
      :style="{ animationDelay: delay }"
      class="motion-safe:animate-wait"
      >.</span
    >
  </span>
</template>
