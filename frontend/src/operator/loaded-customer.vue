<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { isMissing } from "@/api/problem";
import BackLink from "@/operator/back-link.vue";
import CustomerDetails from "@/operator/customer-details.vue";
import { customerQuery } from "@/operator/queries";
import LoadedPage from "@/ui/loaded-page.vue";
import MessagePage from "@/ui/message-page.vue";
import type { PageNames } from "@/ui/page-names";
import { useTrouble } from "@/ui/use-trouble";

const { id, names } = defineProps<{ id: string; names: PageNames }>();

const { state: customer } = useQuery(customerQuery(id));
const trouble = useTrouble(() => customer);
</script>

<template>
  <MessagePage
    v-if="isMissing(trouble)"
    text="Demo accounts are deleted after 24 hours."
    title="There's no customer with this ID"
  >
    <BackLink />
  </MessagePage>
  <LoadedPage v-else v-slot="{ data }" :names="names" :query="customer">
    <CustomerDetails :customer="data" />
  </LoadedPage>
</template>
