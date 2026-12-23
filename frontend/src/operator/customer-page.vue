<script setup lang="ts">
import LoadedCustomer from "@/operator/loaded-customer.vue";
import OperatorGate from "@/operator/operator-gate.vue";
import type { PageNames } from "@/ui/page-names";

const { id } = defineProps<{ id: string }>();

const NAMES: PageNames = {
  loading: "Loading the customer",
  trouble: "The customer couldn't be loaded",
  hasChart: true,
};
</script>

<template>
  <OperatorGate :names="NAMES"><LoadedCustomer :id="id" :key="id" :names="NAMES" /></OperatorGate>
</template>
