<script setup lang="ts">
import { RouterView } from "vue-router";
import ErrorBoundary from "@/ui/error-boundary.vue";
import SiteFooter from "@/ui/site-footer.vue";
import SiteHeader from "@/ui/site-header.vue";
</script>

<template>
  <div class="flex min-h-dvh flex-col">
    <SiteHeader />
    <div class="grow">
      <ErrorBoundary><RouterView /></ErrorBoundary>
    </div>
    <SiteFooter />
  </div>
</template>
