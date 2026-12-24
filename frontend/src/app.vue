<script setup lang="ts">
import { RouterView } from "vue-router";
import ErrorBoundary from "@/ui/error-boundary.vue";
import SiteHeader from "@/ui/site-header.vue";
</script>

<template>
  <SiteHeader />
  <ErrorBoundary><RouterView /></ErrorBoundary>
</template>
