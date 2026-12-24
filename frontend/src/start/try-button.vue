<script setup lang="ts">
import { useStartDemo } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const emit = defineEmits<{ started: [] }>();

const demo = useStartDemo(() => emit("started"));
</script>

<template>
  <div>
    <ActionButton
      :busy="demo.isPending"
      size="large"
      waiting="Making your account…"
      @click="demo.start(undefined)"
    >
      <slot />
    </ActionButton>
    <ErrorText :error="demo.error" />
  </div>
</template>
