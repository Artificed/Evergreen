<script setup lang="ts">
import { usePortal } from "@/api/queries";
import { goTo } from "@/lib/leave";
import { useLeaving } from "@/lib/use-leaving";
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
      @click="portal.start(undefined, ({ url }) => goTo(url))"
    >
      <template v-if="isLeaving">Opening Stripe…</template>
      <slot v-else />
    </ActionButton>
    <ErrorText :error="portal.error" />
  </div>
</template>
