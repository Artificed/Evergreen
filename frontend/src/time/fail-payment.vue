<script setup lang="ts">
import { useFailPayment } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { disabled } = defineProps<{ disabled: boolean }>();

const fail = useFailPayment();
</script>

<template>
  <div>
    <ActionButton
      :busy="fail.isPending"
      :disabled="disabled"
      look="plain"
      waiting="Changing the card…"
      @click="fail.start(undefined)"
    >
      Make the next payment fail
    </ActionButton>
    <ErrorText :error="fail.error" />
  </div>
</template>
