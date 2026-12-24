<script setup lang="ts">
import SiteHealth from "@/health/site-health.vue";
import OperatorGate from "@/operator/operator-gate.vue";
import type { PageNames } from "@/ui/page-names";

const NAMES: PageNames = {
  loading: "Loading the health of the site",
  trouble: "The health of the site couldn't be loaded",
};
</script>

<template>
  <OperatorGate :names="NAMES"><SiteHealth :names="NAMES" /></OperatorGate>
</template>
