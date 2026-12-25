<script setup lang="ts">
import { useQuery } from "@tanstack/vue-query";
import { watch } from "vue";
import { useRouter } from "vue-router";
import { explain } from "@/api/problem";
import { addressBeforeLogin } from "@/api/visit";
import FailedLogin from "@/operator/failed-login.vue";
import { finishedLoginQuery } from "@/operator/queries";
import LoadedPage from "@/ui/loaded-page.vue";

const { code, state } = defineProps<{ code: string; state: string }>();

const NAMES = { loading: "Logging you in", error: "The login didn't work" };

const router = useRouter();
const { state: login } = useQuery(finishedLoginQuery({ code, state }));

watch(
  () => login.data,
  (isDone) => {
    if (isDone) {
      router.replace(addressBeforeLogin());
    }
  },
  { immediate: true },
);
</script>

<template>
  <FailedLogin v-if="login.error" :text="explain(login.error)" />
  <LoadedPage v-else :names="NAMES" :query="login" />
</template>
