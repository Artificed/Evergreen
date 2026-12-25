<script setup lang="ts">
import { computed } from "vue";
import { useFailPayment } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { disabled } = defineProps<{ disabled: boolean }>();

const fail = useFailPayment();
const isBusy = computed(() => fail.isPending || fail.isSuccess);
</script>

<template>
  <ActionButton
    :busy="isBusy"
    :disabled="disabled"
    look="plain"
    waiting="Changing the card…"
    @click="fail.start(undefined)"
  >
    Make the next payment fail
  </ActionButton>
  <ErrorText :error="fail.error" />
</template>
