<script setup lang="ts">
import { useRoute } from "vue-router";
import type { Schema } from "@/api/client";
import { rememberPlace } from "@/api/visit";
import { goTo } from "@/lib/leave";
import { useLeaving } from "@/lib/use-leaving";
import { useLogin } from "@/operator/queries";
import ActionButton from "@/ui/action-button.vue";
import type { ButtonStyle } from "@/ui/button-style";
import ErrorText from "@/ui/error-text.vue";

const {
  isRetry,
  look = "solid",
  size = "normal",
} = defineProps<ButtonStyle & { isRetry?: boolean }>();

const route = useRoute();
const login = useLogin();
const isLeaving = useLeaving(login);

function leave({ url }: Schema<"NextPage">) {
  if (!isRetry) {
    rememberPlace(route.fullPath);
  }
  goTo(url);
}
</script>

<template>
  <div>
    <ActionButton
      :busy="isLeaving"
      :look="look"
      :size="size"
      waiting="Opening the login page…"
      @click="login.start(undefined, leave)"
    >
      <slot />
    </ActionButton>
    <ErrorText :error="login.error" />
  </div>
</template>
