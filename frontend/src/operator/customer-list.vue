<script setup lang="ts">
import { useInfiniteQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { useRoute, useRouter } from "vue-router";
import CustomerSearch from "@/operator/customer-search.vue";
import CustomerTable from "@/operator/customer-table.vue";
import { customersQuery } from "@/operator/queries";
import LoadedSection from "@/ui/loaded-section.vue";
import ShowMore from "@/ui/show-more.vue";

const { onlyMe } = defineProps<{ onlyMe: boolean }>();

const route = useRoute();
const router = useRouter();
const search = computed(() => String(route.query.search ?? ""));

const { state: found } = useInfiniteQuery(() => customersQuery(search.value));
const customers = computed(() => found.data?.pages.flatMap(({ items }) => items));

const find = (text: string) => router.push({ query: text ? { search: text } : {} });
</script>

<template>
  <section>
    <h2 class="text-section">Customers</h2>
    <CustomerSearch :search="search" class="mt-4.5" @search="find" />
    <div class="mt-6" role="status">
      <p v-if="customers?.length === 0">
        {{
          onlyMe
            ? "You can only find your own demo account here."
            : "There's no customer with this ID. Demo accounts are deleted after 24 hours."
        }}
      </p>
    </div>
    <LoadedSection :query="found" height="h-28">
      <CustomerTable v-if="customers && customers.length > 0" :customers="customers" />
    </LoadedSection>
    <ShowMore :query="found" />
  </section>
</template>
