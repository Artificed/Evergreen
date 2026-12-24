<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";
import { describeComparison } from "@/health/describe-health";
import type { Comparison } from "@/health/queries";
import { formatList } from "@/lib/format";
import { shortId } from "@/operator/describe-customer";

const { comparison } = defineProps<{ comparison: Comparison | null }>();

const accounts = computed(() => comparison?.accounts ?? []);
</script>

<template>
  <section>
    <h2 class="text-section">Nightly comparison with Stripe</h2>
    <p class="mt-3 max-w-[38em]">
      {{ comparison ? describeComparison(comparison) : "There hasn't been one yet." }}
    </p>
    <ul v-if="accounts.length > 0" class="mt-6 border-b border-rule">
      <li
        v-for="{ customer_id, fields } in accounts"
        :key="customer_id"
        class="grid gap-x-8 border-t border-rule py-2.5 wrap-anywhere md:grid-cols-[7rem_1fr]"
      >
        <RouterLink :to="`/operator/customers/${customer_id}`">{{
          shortId(customer_id)
        }}</RouterLink>
        <span>
          {{ fields.length > 0 ? `Different in ${formatList(fields)}` : "Couldn't be compared" }}
        </span>
      </li>
    </ul>
  </section>
</template>
