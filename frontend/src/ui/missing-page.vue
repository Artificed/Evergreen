<script setup lang="ts">
import { RouterLink } from "vue-router";
import { buttonStyle } from "@/ui/button-style";
import MessagePage from "@/ui/message-page.vue";
</script>

<template>
  <MessagePage text="The address may have a typo in it." title="There's no page here">
    <RouterLink :class="buttonStyle()" to="/">Go to the start</RouterLink>
  </MessagePage>
</template>
