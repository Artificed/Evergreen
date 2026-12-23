<script setup lang="ts">
import { computed } from "vue";
import { type ButtonStyle, buttonStyle } from "@/ui/button-style";

type Props = ButtonStyle & { busy?: boolean; disabled?: boolean; type?: "button" | "submit" };

const { busy, disabled, look = "solid", size = "normal", type = "button" } = defineProps<Props>();

const isBlocked = computed(() => busy || disabled);

function stopWhenBlocked(event: Event) {
  if (isBlocked.value) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}
</script>

<template>
  <button
    :aria-busy="busy || undefined"
    :aria-disabled="isBlocked || undefined"
    :class="buttonStyle({ look, size })"
    :type="type"
    @click.capture="stopWhenBlocked"
  >
    <slot />
  </button>
</template>
