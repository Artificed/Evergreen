<script setup lang="ts">
import { RouterLink } from "vue-router";
import LoginButton from "@/operator/login-button.vue";
import { buttonStyle } from "@/ui/button-style";
import MessagePage from "@/ui/message-page.vue";

const { text } = defineProps<{ text?: string }>();
</script>

<template>
  <MessagePage :text="text" title="The login didn't work" tone="bad">
    <LoginButton is-retry>Try again</LoginButton>
    <RouterLink :class="buttonStyle({ look: 'plain' })" to="/operator">
      Go on without a login
    </RouterLink>
  </MessagePage>
</template>
