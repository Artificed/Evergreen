<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { RouterView, useRoute } from "vue-router";
import { demoQuery, operatorQuery } from "@/api/queries";
import LoginButton from "@/operator/login-button.vue";
import TryButton from "@/start/try-button.vue";
import LoadedPage from "@/ui/loaded-page.vue";
import MessagePage from "@/ui/message-page.vue";

const NAMES = {
  loading: "Loading the operator page",
  trouble: "The operator page couldn't be loaded",
};

const route = useRoute();
const { state: operator } = useQuery(operatorQuery);
const { state: demo } = useQuery({ ...demoQuery, enabled: () => operator.data === false });
const session = computed(() => (operator.data === false ? demo : operator));
</script>

<template>
  <LoadedPage v-slot="{ data: hasAccess }" :names="NAMES" :query="session">
    <RouterView v-if="hasAccess" :key="`${operator.data ? 'operator' : 'visitor'} ${route.path}`" />
    <MessagePage
      v-else
      text="Without a login, the operator page only shows your own demo account."
      title="There's no demo account here"
    >
      <TryButton>Start a new demo</TryButton>
      <LoginButton look="plain" size="large">Log in as an operator</LoginButton>
    </MessagePage>
  </LoadedPage>
</template>
