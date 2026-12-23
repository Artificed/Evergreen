<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { type Me, meQuery } from "@/api/queries";
import LoadedPage from "@/ui/loaded-page.vue";
import type { PageNames } from "@/ui/page-names";

const { names } = defineProps<{ names: PageNames }>();
defineSlots<{ default: (loaded: { me: Me }) => unknown }>();

const { state: account } = useQuery(meQuery);
</script>

<template>
  <LoadedPage v-slot="{ data }" :names="names" :query="account"><slot :me="data" /></LoadedPage>
</template>
