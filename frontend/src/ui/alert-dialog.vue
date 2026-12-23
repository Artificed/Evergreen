<script setup lang="ts">
import {
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogRoot,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "reka-ui";

const { text, title } = defineProps<{ title: string; text: string }>();
</script>

<template>
  <AlertDialogRoot>
    <AlertDialogTrigger as-child><slot name="trigger" /></AlertDialogTrigger>
    <AlertDialogPortal>
      <AlertDialogOverlay class="fixed inset-0 bg-ink/55" />
      <AlertDialogContent
        class="fixed inset-x-4 bottom-4 mx-auto max-w-md animate-appear rounded-panel bg-paper p-6 motion-reduce:animate-none sm:top-1/4 sm:bottom-auto"
      >
        <AlertDialogTitle class="text-section">{{ title }}</AlertDialogTitle>
        <AlertDialogDescription class="mt-3">{{ text }}</AlertDialogDescription>
        <div class="mt-6 flex flex-wrap gap-3">
          <slot />
          <AlertDialogCancel as-child><slot name="keep" /></AlertDialogCancel>
        </div>
        <slot name="after" />
      </AlertDialogContent>
    </AlertDialogPortal>
  </AlertDialogRoot>
</template>
