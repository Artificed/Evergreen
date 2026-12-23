<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { computed } from "vue";
import { useAccount } from "@/account/account-context";
import { invoicesQuery } from "@/api/queries";
import { useLastLoaded } from "@/api/use-last-loaded";
import { linkInvoices } from "@/assistant/describe-answer";

const { text } = defineProps<{ text: string }>();

const account = useAccount();
const invoices = useLastLoaded(useQuery(() => invoicesQuery(account.me.version)));
const parts = computed(() => linkInvoices(text, invoices.data ?? []));
</script>

<template>
  <p class="max-w-[38em] whitespace-pre-line">
    <template v-for="(part, index) in parts" :key="index">
      <a
        v-if="part.page"
        :href="part.page"
        class="whitespace-nowrap"
        rel="noreferrer"
        target="_blank"
      >
        {{ part.text }}
      </a>
      <template v-else>{{ part.text }}</template>
    </template>
  </p>
</template>
