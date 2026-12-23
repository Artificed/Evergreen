<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import FailedLogin from "@/operator/failed-login.vue";
import FinishLogin from "@/operator/finish-login.vue";
import OperatorGate from "@/operator/operator-gate.vue";
import OperatorOverview from "@/operator/operator-overview.vue";
import type { PageNames } from "@/ui/page-names";

const NAMES: PageNames = {
  loading: "Loading the operator page",
  trouble: "The operator page couldn't be loaded",
};

const route = useRoute();

const cameBack = computed(() => {
  const { code, state } = route.query;
  return code && state ? { code: String(code), state: String(state) } : null;
});
</script>

<template>
  <FailedLogin
    v-if="route.query.error !== undefined"
    text="The login page sent you back without logging you in."
  />
  <FinishLogin
    v-else-if="cameBack"
    :key="cameBack.state"
    :code="cameBack.code"
    :state="cameBack.state"
  />
  <OperatorGate v-else :names="NAMES"><OperatorOverview :names="NAMES" /></OperatorGate>
</template>
