<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { isMissing } from "@/api/problem";
import BackLink from "@/operator/back-link.vue";
import CustomerDetails from "@/operator/customer-details.vue";
import { customerQuery } from "@/operator/queries";
import LoadedPage from "@/ui/loaded-page.vue";
import MessagePage from "@/ui/message-page.vue";
import { useTrouble } from "@/ui/use-trouble";

const { id } = defineProps<{ id: string }>();

const NAMES = {
  loading: "Loading the customer",
  trouble: "The customer couldn't be loaded",
  hasChart: true,
};

const { state: customer } = useQuery(customerQuery(id));
const trouble = useTrouble(() => customer);
</script>

<template>
  <MessagePage
    v-if="isMissing(trouble)"
    text="The account may already be deleted."
    title="There's no customer with this ID"
  >
    <BackLink />
  </MessagePage>
  <LoadedPage v-else v-slot="{ data }" :names="NAMES" :query="customer">
    <CustomerDetails :customer="data" />
  </LoadedPage>
</template>
