<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { demoQuery, operatorQuery } from "@/api/queries";
import LoginButton from "@/operator/login-button.vue";
import TryButton from "@/start/try-button.vue";
import LoadedPage from "@/ui/loaded-page.vue";
import MessagePage from "@/ui/message-page.vue";
import type { PageNames } from "@/ui/page-names";

const { names } = defineProps<{ names: PageNames }>();

const { state: operator } = useQuery(operatorQuery);
const { state: demo } = useQuery({ ...demoQuery, enabled: () => operator.data === false });
const session = computed(() => (operator.data === false ? demo : operator));
</script>

<template>
  <LoadedPage v-slot="{ data: mayLook }" :names="names" :query="session">
    <slot v-if="mayLook" :key="operator.data ? 'operator' : 'visitor'" />
    <MessagePage
      v-else
      text="Visitors see their own demo account on this page. The login is only for the people who run this site."
      title="There's no demo account here"
    >
      <TryButton>Start a new demo</TryButton>
      <LoginButton look="plain" size="large">Log in as an operator</LoginButton>
    </MessagePage>
  </LoadedPage>
</template>
