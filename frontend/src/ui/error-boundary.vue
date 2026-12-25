<script setup lang="ts">
import { onErrorCaptured, ref } from "vue";
import { useRouter } from "vue-router";
import { reload } from "@/lib/leave";
import { rememberNavigation } from "@/lib/use-focus-on-navigation";
import ActionButton from "@/ui/action-button.vue";
import MessagePage from "@/ui/message-page.vue";

const router = useRouter();
const hasError = ref(false);

onErrorCaptured((error) => {
  rememberNavigation(router);
  hasError.value = true;
  reportError(error);
  return false;
});

router.afterEach(() => {
  hasError.value = false;
});
</script>

<template>
  <MessagePage
    v-if="hasError"
    text="That's a bug in Evergreen."
    title="This page stopped working"
    tone="bad"
  >
    <ActionButton @click="reload">Load the page again</ActionButton>
  </MessagePage>
  <slot v-else />
</template>
