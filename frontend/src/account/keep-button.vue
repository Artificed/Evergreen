<script setup lang="ts">
import { useResume } from "@/api/queries";
import ActionButton from "@/ui/action-button.vue";
import ErrorText from "@/ui/error-text.vue";

const { name } = defineProps<{ name: string }>();
const emit = defineEmits<{ news: [text: string] }>();

const resume = useResume();

const keep = () => resume.start(undefined, () => emit("news", `Stripe is keeping ${name} on`));
</script>

<template>
  <div>
    <ActionButton :busy="resume.isPending" :waiting="`Keeping ${name}…`" @click="keep">
      Keep {{ name }}
    </ActionButton>
    <ErrorText :error="resume.error" />
  </div>
</template>
