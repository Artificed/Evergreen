<script setup lang="ts">
import { RouterLink } from "vue-router";
import { formatAgo } from "@/lib/format";
import { useNow } from "@/lib/use-now";
import { describePlan, shortId } from "@/operator/describe-customer";
import type { CustomerSummary } from "@/operator/queries";

const { customers } = defineProps<{ customers: readonly CustomerSummary[] }>();

const now = useNow();
</script>

<template>
  <table class="numbers w-full border-b border-rule">
    <caption class="sr-only">
      Customers, newest first
    </caption>
    <thead class="text-left text-soft">
      <tr class="*:py-1.5 *:font-normal *:not-last:pr-4">
        <th scope="col">Customer</th>
        <th scope="col">Plan</th>
        <th class="text-right" scope="col">Started</th>
      </tr>
    </thead>
    <tbody>
      <tr
        v-for="customer in customers"
        :key="customer.id"
        class="border-t border-rule *:py-2.5 *:not-last:pr-4 first:border-ink hover:bg-wash"
      >
        <th class="text-left font-normal" scope="row">
          <RouterLink :to="`/operator/customers/${customer.id}`">
            {{ shortId(customer.id) }}
          </RouterLink>
        </th>
        <td :class="{ 'text-alarm': customer.banner }">{{ describePlan(customer) }}</td>
        <td class="text-right">{{ formatAgo(customer.created_at, now) }}</td>
      </tr>
    </tbody>
  </table>
</template>
