<script setup lang="ts">
import AccountDays from "@/account/account-days.vue";
import LoadedAccount from "@/account/loaded-account.vue";
import SignedIn from "@/account/signed-in.vue";
import type { PageNames } from "@/ui/page-names";

const NAMES: PageNames = {
  loading: "Loading your account",
  trouble: "Your account couldn't be loaded",
  hasChart: true,
};
</script>

<template>
  <SignedIn :names="NAMES">
    <LoadedAccount v-slot="{ me }" :names="NAMES"><AccountDays :me="me" /></LoadedAccount>
  </SignedIn>
</template>
