<script setup lang="ts">
import { computed } from "vue";
import type { CustomerDetails } from "@/operator/queries";

const { customer } = defineProps<{ customer: CustomerDetails }>();

const ids = computed(() =>
  [
    { name: "Evergreen", id: customer.account.id },
    { name: "Stripe", id: customer.stripe_id },
    { name: "Test clock", id: customer.clock_id },
  ].filter(({ id }) => id),
);
</script>

<template>
  <dl class="border-b border-rule">
    <div v-for="{ id, name } in ids" :key="name" class="border-t border-rule py-2.5">
      <dt class="text-small text-soft">{{ name }}</dt>
      <dd class="wrap-anywhere">{{ id }}</dd>
    </div>
  </dl>
</template>
