<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { demoQuery } from "@/api/queries";
import TryButton from "@/start/try-button.vue";
import LoadedPage from "@/ui/loaded-page.vue";
import MessagePage from "@/ui/message-page.vue";
import type { PageNames } from "@/ui/page-names";

const { names } = defineProps<{ names: PageNames }>();

const { state: visit } = useQuery(demoQuery);
</script>

<template>
  <LoadedPage v-slot="{ data: isSignedIn }" :names="names" :query="visit">
    <slot v-if="isSignedIn" />
    <MessagePage
      v-else
      text="Demo accounts are deleted after 24 hours. A new one starts on the Free plan."
      title="There's no demo account here"
    >
      <TryButton>Start a new demo</TryButton>
    </MessagePage>
  </LoadedPage>
</template>
