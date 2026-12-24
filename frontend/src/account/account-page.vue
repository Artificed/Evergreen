<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import AccountDays from "@/account/account-days.vue";
import { demoQuery, meQuery } from "@/api/queries";
import TryButton from "@/start/try-button.vue";
import LoadedPage from "@/ui/loaded-page.vue";
import MessagePage from "@/ui/message-page.vue";

const NAMES = {
  loading: "Loading your account",
  trouble: "Your account couldn't be loaded",
  hasChart: true,
};

const { state: demo } = useQuery(demoQuery);
const { state: account } = useQuery({ ...meQuery, enabled: () => demo.data === true });
</script>

<template>
  <LoadedPage v-slot="{ data: isSignedIn }" :names="NAMES" :query="demo">
    <LoadedPage v-if="isSignedIn" v-slot="{ data: me }" :names="NAMES" :query="account">
      <AccountDays :me="me" />
    </LoadedPage>
    <MessagePage
      v-else
      text="Demo accounts are deleted after 24 hours."
      title="There's no demo account here"
    >
      <TryButton>Start a new demo</TryButton>
    </MessagePage>
  </LoadedPage>
</template>
