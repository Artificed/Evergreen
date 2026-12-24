<script setup lang="ts">
import { usePortal } from "@/api/queries";
import { goTo, useLeaving } from "@/lib/leave";
import ActionButton from "@/ui/action-button.vue";
import type { ButtonStyle } from "@/ui/button-style";
import ErrorText from "@/ui/error-text.vue";

const { look = "solid" } = defineProps<Pick<ButtonStyle, "look">>();

const portal = usePortal();
const isLeaving = useLeaving(portal);
</script>

<template>
  <div>
    <ActionButton
      :busy="isLeaving"
      :look="look"
      waiting="Opening Stripe…"
      @click="portal.start(undefined, ({ url }) => goTo(url))"
    >
      <slot />
    </ActionButton>
    <ErrorText :error="portal.error" />
  </div>
</template>
