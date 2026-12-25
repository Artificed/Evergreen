<script setup lang="ts">
import { RouterLink } from "vue-router";
import { describeRefund } from "@/assistant/describe-answer";
import type { Refund } from "@/assistant/queries";
import { buttonStyle } from "@/ui/button-style";

const { refund } = defineProps<{ refund: Refund }>();
</script>

<template>
  <div class="rounded-panel bg-wash px-5 pt-4 pb-5">
    <p>{{ describeRefund(refund) }}</p>
    <p v-if="refund.note" class="mt-1 whitespace-pre-line">Note: {{ refund.note }}</p>
    <RouterLink
      v-if="refund.state === 'waiting'"
      :class="buttonStyle({ look: 'plain', size: 'small' })"
      class="mt-3.5"
      to="/operator"
    >
      Decide on the operator page
    </RouterLink>
  </div>
</template>
